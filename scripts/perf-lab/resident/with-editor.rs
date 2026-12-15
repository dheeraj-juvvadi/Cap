use cap_editor::{AudioOutput, EditorFrameOutput, EditorInstance, FrameLayout};
use cap_export::{
    ExporterBase,
    mp4::{ExportCompression, Mp4ExportSettings},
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

fn high_water_mib() -> f64 {
    let mut usage = std::mem::MaybeUninit::<libc::rusage>::uninit();
    // getrusage initializes the structure on success. macOS reports bytes.
    unsafe {
        assert_eq!(libc::getrusage(libc::RUSAGE_SELF, usage.as_mut_ptr()), 0);
        usage.assume_init().ru_maxrss as f64 / 1048576.0
    }
}

#[tokio::main(flavor = "multi_thread", worker_threads = 3)]
async fn main() -> anyhow::Result<()> {
    let project = PathBuf::from(std::env::args_os().nth(1).unwrap());
    anyhow::ensure!(project.join(".disposable-benchmark").is_file());
    let output = project.join("output/result.mp4");
    let expected = output.exists();
    let (tx, rx) = mpsc::channel();
    let editor = EditorInstance::new_with_audio_output(
        project.clone(),
        |_| {},
        Box::new(move |_: EditorFrameOutput, _: FrameLayout| {
            let _ = tx.send(());
        }),
        None,
        Arc::new(AudioOutput::new_headless(Box::new(|_, _| {}))),
    )
    .await
    .map_err(anyhow::Error::msg)?;
    editor
        .preview_tx
        .send(Some((0, 30, XY::new(1280, 720))))
        .map_err(|_| anyhow::anyhow!("preview task stopped"))?;
    rx.recv_timeout(Duration::from_secs(15))?;
    let mut sample_counts = Vec::new();
    for seg in editor.segment_medias.iter() {
        for loader in [&seg.audio, &seg.system_audio] {
            let completed = loader
                .get()
                .await
                .map_err(|e| anyhow::anyhow!(e.to_string()))?;
            let data = completed.ok_or_else(|| anyhow::anyhow!("expected both audio tracks"))?;
            sample_counts.push(data.sample_count());
        }
    }
    anyhow::ensure!(sample_counts.len() == 2 && sample_counts.iter().all(|n| *n > 1198 * 48000));
    let config = editor.project_config.1.borrow().clone();
    let tracks = config.timeline.as_ref().unwrap().audio_segments.len();
    anyhow::ensure!((tracks == 0 && expected) || (tracks == 1 && !expected));
    let first = Arc::new(AtomicU64::new(0));
    let callback = first.clone();
    let settings = Mp4ExportSettings {
        resolution_base: XY::new(1280, 720),
        fps: 30,
        compression: ExportCompression::Maximum,
        custom_bpp: None,
        force_ffmpeg_decoder: false,
        optimize_filesize: false,
    };
    let ready_mib = high_water_mib();
    let start = Instant::now();
    let base = ExporterBase::builder(project)
        .with_config(config)
        .with_output_path(output.clone())
        .build_for_mp4(Arc::new(AtomicBool::new(false)))
        .await
        .map_err(|e| anyhow::anyhow!(e.to_string()))?;
    let prepare_ms = start.elapsed().as_secs_f64() * 1000.;
    let streaming = base.uses_streaming_audio();
    let nframes = base.total_frames(30);
    let result = settings
        .export_prepared(base, move |_| {
            let _ = callback.compare_exchange(
                0,
                start.elapsed().as_micros() as u64,
                Ordering::Relaxed,
                Ordering::Relaxed,
            );
            true
        })
        .await
        .map_err(anyhow::Error::msg)?;
    let total_ms = start.elapsed().as_secs_f64() * 1000.;
    let finish_mib = high_water_mib();
    anyhow::ensure!(result == output && nframes == 300);
    println!(
        "{}",
        serde_json::json!({
            "ready_mib":ready_mib,"finish_mib":finish_mib,"prepare_ms":prepare_ms,
            "first_ms":first.load(Ordering::Relaxed) as f64 / 1000.,
            "total_ms":total_ms,"samples":sample_counts,"frames":nframes,
            "streaming":streaming,"overlay_count":tracks,"replacing":expected
        })
    );
    editor.dispose().await;
    Ok(())
}
