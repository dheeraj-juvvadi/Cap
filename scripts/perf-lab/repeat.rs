use cap_export::{
    ExporterBase,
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

#[tokio::main(flavor = "multi_thread", worker_threads = 3)]
async fn main() -> anyhow::Result<()> {
    let mut args = std::env::args_os().skip(1);
    let mode = args.next().unwrap();
    let project = PathBuf::from(args.next().unwrap());
    let output = PathBuf::from(args.next().unwrap());
    anyhow::ensure!(output == project.join("output").join("result.mp4"));
    anyhow::ensure!(project.join(".disposable-benchmark").is_file());
    let config = ProjectConfiguration::load(&project)?;
    let control = Arc::new(AtomicBool::new(false));
    let first = Arc::new(AtomicU64::new(0));
    let recorded = first.clone();
    let height = std::env::var("BENCH_HEIGHT").unwrap().parse::<u32>()?;
    let fps = std::env::var("BENCH_FPS").unwrap().parse::<u32>()?;
    let settings = Mp4ExportSettings {
        fps,
        resolution_base: XY::new(height * 16 / 9, height),
        compression: ExportCompression::Social,
        custom_bpp: None,
        force_ffmpeg_decoder: false,
        optimize_filesize: false,
    };
    let start = Instant::now();
    let base = ExporterBase::builder(project)
        .with_config(config)
        .with_output_path(output.clone())
        .build_for_mp4(control)
        .await
        .map_err(|e| anyhow::anyhow!(e.to_string()))?;
    let prepare_ms = start.elapsed().as_secs_f64() * 1000.;
    let streaming = base.uses_streaming_audio();
    let frames = base.total_frames(fps);
    let on_progress = move |_| {
        let _ = recorded.compare_exchange(
            0,
            start.elapsed().as_micros() as u64,
            Ordering::Relaxed,
            Ordering::Relaxed,
        );
        true
    };
    let written = if mode == "turbo" {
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
    let total_ms = start.elapsed().as_secs_f64() * 1000.;
    anyhow::ensure!(written == output);
    println!(
        "{}",
        serde_json::json!({
            "prepare_ms":prepare_ms,"total_ms":total_ms,"first_ms":first.load(Ordering::Relaxed) as f64/1000.,
            "frames":frames,"streaming":streaming,"fps":fps,"height":height,
        })
    );
    Ok(())
}
