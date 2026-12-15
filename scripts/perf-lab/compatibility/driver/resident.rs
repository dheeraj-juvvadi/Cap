use cap_editor::{AudioOutput, EditorFrameOutput, EditorInstance, FrameLayout};
use cap_export::{
    ExporterBase,
    mp4::{ExportCompression, Mp4ExportSettings, turbo::TurboOptions},
};
use cap_project::XY;
use std::{
    path::PathBuf,
    sync::{
        Arc,
        atomic::{AtomicBool, AtomicU64, Ordering},
        mpsc,
    },
    time::{Duration, Instant},
};

fn elapsed_ms(start: Instant) -> f64 {
    start.elapsed().as_secs_f64() * 1_000.
}

#[cfg(unix)]
fn usage() -> (f64, f64) {
    let mut slot = std::mem::MaybeUninit::<libc::rusage>::uninit();
    let r = unsafe {
        assert_eq!(libc::getrusage(libc::RUSAGE_SELF, slot.as_mut_ptr()), 0);
        slot.assume_init()
    };
    let to_ms = |t: libc::timeval| t.tv_sec as f64 * 1_000.0 + t.tv_usec as f64 / 1_000.0;
    let unit = if cfg!(target_os = "macos") {
        1_048_576.0
    } else {
        1_024.0
    };
    (
        to_ms(r.ru_utime) + to_ms(r.ru_stime),
        r.ru_maxrss as f64 / unit,
    )
}

#[cfg(windows)]
fn usage() -> (f64, f64) {
    use std::ffi::c_void;

    #[repr(C)]
    #[derive(Default)]
    struct Counters {
        size: u32,
        faults: u32,
        peak: usize,
        other: [usize; 7],
    }
    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn GetCurrentProcess() -> *mut c_void;
        fn K32GetProcessMemoryInfo(process: *mut c_void, counters: *mut Counters, size: u32)
        -> i32;
        fn GetProcessTimes(
            process: *mut c_void,
            created: *mut u64,
            exited: *mut u64,
            kernel: *mut u64,
            user: *mut u64,
        ) -> i32;
    }
    let size = std::mem::size_of::<Counters>() as u32;
    let mut memory = Counters {
        size,
        ..Counters::default()
    };
    let (mut created, mut exited, mut kernel, mut user) = (0, 0, 0, 0);
    unsafe {
        let process = GetCurrentProcess();
        assert_ne!(K32GetProcessMemoryInfo(process, &mut memory, size), 0);
        assert_ne!(
            GetProcessTimes(process, &mut created, &mut exited, &mut kernel, &mut user),
            0
        );
    }
    (
        (kernel + user) as f64 / 10_000.0,
        memory.peak as f64 / 1_048_576.0,
    )
}

#[tokio::main(flavor = "multi_thread", worker_threads = 3)]
async fn main() -> anyhow::Result<()> {
    let project = PathBuf::from(std::env::args_os().nth(1).unwrap());
    anyhow::ensure!(project.join(".disposable-benchmark").is_file());
    let height: u32 = std::env::var("BENCH_HEIGHT")?.parse()?;
    let turbo = std::env::var("BENCH_TURBO")? == "1";
    let case = std::env::var("BENCH_CASE")?;
    let output = project.join("output/result.mp4");
    let replacing = output.exists();
    let (tx, rx) = mpsc::channel();
    let (initial_cpu, _) = usage();
    let open = Instant::now();
    let meta = cap_project::RecordingMeta::load_for_project(&project)
        .map_err(|error| anyhow::anyhow!(error.to_string()))?;
    let recordings =
        cap_rendering::ProjectRecordingsMeta::new(&project, meta.studio_meta().unwrap())
            .map_err(anyhow::Error::msg)?;
    let editor = EditorInstance::new_with_preloaded_recordings(
        project.clone(),
        |_| {},
        Box::new(move |_: EditorFrameOutput, _: FrameLayout| {
            let _ = tx.send(elapsed_ms(open));
        }),
        None,
        cap_editor::EditorFrameFormat::Rgba,
        Arc::new(AudioOutput::new_headless(Box::new(|_, _| {}))),
        Arc::new(recordings),
    )
    .await
    .map_err(anyhow::Error::msg)?;
    let open_ms = elapsed_ms(open);
    editor
        .preview_tx
        .send(Some((0, 30, XY::new(1280, 720))))
        .map_err(|_| anyhow::anyhow!("preview task stopped"))?;
    let preview_ms = rx.recv_timeout(Duration::from_secs(45))?;
    let mut sample_counts = Vec::new();
    let mut ready_tracks = 0;
    for seg in editor.segment_medias.iter() {
        for loader in [&seg.audio, &seg.system_audio] {
            if case == "cold" {
                let progress = loader.progress();
                anyhow::ensure!(progress.error.is_none());
                ready_tracks += usize::from(progress.complete);
                sample_counts.push(progress.ready_frames);
                continue;
            }
            let completed = loader
                .get()
                .await
                .map_err(|e| anyhow::anyhow!(e.to_string()))?;
            let data = completed.ok_or_else(|| anyhow::anyhow!("expected two source tracks"))?;
            sample_counts.push(data.sample_count());
            ready_tracks += 1;
        }
    }
    let ready_ms = elapsed_ms(open);
    let config = editor.project_config.1.borrow().clone();
    let first = Arc::new(AtomicU64::new(0));
    let callback = first.clone();
    let settings = Mp4ExportSettings {
        resolution_base: XY::new(height * 16 / 9, height),
        fps: 30,
        compression: ExportCompression::Social,
        custom_bpp: None,
        force_ffmpeg_decoder: false,
        optimize_filesize: false,
    };
    let (ready_cpu, ready_mib) = usage();
    let start = Instant::now();
    let builder = ExporterBase::builder(project)
        .with_config(config)
        .with_output_path(output.clone());
    let builder = if case == "missing" {
        builder
    } else {
        builder.with_editor_audio(&editor.segment_medias)
    };
    let base = builder
        .build_for_mp4(Arc::new(AtomicBool::new(false)))
        .await
        .map_err(|e| anyhow::anyhow!(e.to_string()))?;
    let prepare_ms = elapsed_ms(start);
    let reused = base.reused_audio_tracks();
    let streaming = base.uses_streaming_audio();
    let nframes = base.total_frames(30);
    let on_progress = move |_| {
        let _ = callback.compare_exchange(
            0,
            start.elapsed().as_micros() as u64,
            Ordering::Relaxed,
            Ordering::Relaxed,
        );
        true
    };
    let result = if turbo {
        settings
            .export_prepared_turbo(
                base,
                TurboOptions {
                    chunks: Some(2),
                    strict: true,
                },
                on_progress,
            )
            .await
    } else {
        settings.export_prepared(base, on_progress).await
    }
    .map_err(anyhow::Error::msg)?;
    let total_ms = elapsed_ms(start);
    let end_to_end_ms = elapsed_ms(open);
    let (finish_cpu, peak_mib) = usage();
    anyhow::ensure!(result == output);
    println!(
        "{}",
        serde_json::json!({
            "open_ms":open_ms, "preview_ms":preview_ms, "ready_ms":ready_ms,
            "prepare_ms":prepare_ms, "first_ms":first.load(Ordering::Relaxed) as f64 / 1000.,
            "total_ms":total_ms, "end_to_end_ms":end_to_end_ms, "samples":sample_counts,
            "reused":reused, "ready_tracks":ready_tracks, "initial_to_ready_cpu_ms":ready_cpu-initial_cpu,
            "export_cpu_ms":finish_cpu-ready_cpu, "cpu_ms":finish_cpu-initial_cpu,
            "ready_mib":ready_mib, "peak_mib":peak_mib,
            "frames":nframes, "streaming":streaming,"replacing":replacing, "height":height, "turbo":turbo
        })
    );
    editor.dispose().await;
    Ok(())
}
