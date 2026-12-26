use cap_export::{
    ExporterBase,
    audio::{AudioExportFormat, export_audio},
    audio_project::{AudioProjectSources, create_audio_only_project},
    mp4::{ExportCompression, Mp4ExportSettings, turbo::TurboOptions},
};
use cap_project::{ProjectConfiguration, XY};
use std::{
    path::PathBuf,
    sync::{
        Arc,
        atomic::{AtomicBool, AtomicU64, Ordering},
    },
    time::Instant,
};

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
    let mut args = std::env::args().skip(1);
    let mode = args.next().unwrap();
    let project = PathBuf::from(args.next().unwrap());
    let output = PathBuf::from(args.next().unwrap());
    if mode == "setup" {
        let meta = create_audio_only_project(
            &project,
            "Speech with intro and outro",
            &AudioProjectSources {
                microphone: Some(output),
                system_audio: args.next().map(PathBuf::from),
            },
        )?;
        println!("{}", meta.project_path.display());
        return Ok(());
    }
    let replacing = std::env::var_os("EXISTING_MP4").is_some();
    anyhow::ensure!(output.exists() == replacing);
    tracing_subscriber::fmt()
        .with_writer(std::io::stderr)
        .with_ansi(false)
        .with_env_filter("warn")
        .init();
    let config = ProjectConfiguration::load(&project)?;
    let cancel = Arc::new(AtomicBool::new(false));
    let first = Arc::new(AtomicU64::new(0));
    let flag = first.clone();
    let last = Arc::new(AtomicU64::new(0));
    let end = last.clone();
    let reports = Arc::new(AtomicU64::new(0));
    let count = reports.clone();
    let initial_cpu = usage().0;
    let start = Instant::now();
    let progress = move || {
        let time = start.elapsed().as_micros() as u64;
        end.store(time, Ordering::Relaxed);
        count.fetch_add(1, Ordering::Relaxed);
        let _ = flag.compare_exchange(0, time, Ordering::Relaxed, Ordering::Relaxed);
        true
    };
    let mut streaming = None;
    let mut build_us = None;
    let mut frames = None;
    let mut render_start_us = None;
    let mut render_cpu = None;
    if let Some(format) = AudioExportFormat::from_extension(&mode) {
        export_audio(
            project,
            Some(config),
            format,
            output.clone(),
            cancel,
            move |_| {
                progress();
            },
        )
        .await?;
    } else {
        let settings = Mp4ExportSettings {
            fps: std::env::var("BENCH_FPS")?.parse()?,
            resolution_base: {
                let h: u32 = std::env::var("BENCH_HEIGHT")?.parse()?;
                XY::new(h * 16 / 9, h)
            },
            compression: ExportCompression::Social,
            custom_bpp: None,
            force_ffmpeg_decoder: false,
            optimize_filesize: false,
        };
        let base = ExporterBase::builder(project)
            .with_config(config)
            .with_output_path(output.clone())
            .build_for_mp4(cancel)
            .await
            .map_err(|e| anyhow::anyhow!(e.to_string()))?;
        build_us = Some(start.elapsed().as_micros());
        frames = Some(base.total_frames(settings.fps));
        streaming = Some(base.uses_streaming_audio());
        render_cpu = Some(usage().0);
        render_start_us = Some(start.elapsed().as_micros());
        match mode.as_str() {
            "turbo" => {
                settings
                    .export_prepared_turbo(
                        base,
                        TurboOptions {
                            chunks: Some(2),
                            strict: true,
                        },
                        move |_| progress(),
                    )
                    .await
            }
            "mp4" => settings.export_prepared(base, move |_| progress()).await,
            "prepare" => Ok(PathBuf::new()),
            _ => anyhow::bail!("Unknown mode"),
        }
        .map_err(anyhow::Error::msg)?;
    }
    let elapsed = start.elapsed().as_micros();
    let (cpu_ms, peak_mib) = usage();
    println!(
        "{}",
        serde_json::json!({
            "mode": mode, "build_us": build_us, "frames": frames,
            "streaming": streaming, "first_progress_us": first.load(Ordering::Relaxed),
            "start_us":render_start_us, "last_progress_us":last.load(Ordering::Relaxed),
            "reports":reports.load(Ordering::Relaxed),
            "render_cpu_ms":render_cpu.map(|cpu| cpu_ms-cpu),
            "elapsed_us": elapsed, "cpu_ms":cpu_ms-initial_cpu, "peak_mib":peak_mib,
        })
    );
    Ok(())
}
