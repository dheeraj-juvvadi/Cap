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
                system_audio: None,
            },
        )?;
        println!("{}", meta.project_path.display());
        return Ok(());
    }
    anyhow::ensure!(!output.exists());
    let config = ProjectConfiguration::load(&project)?;
    let cancel = Arc::new(AtomicBool::new(false));
    let first = Arc::new(AtomicU64::new(0));
    let flag = first.clone();
    let start = Instant::now();
    let progress = move || {
        let _ = flag.compare_exchange(
            0,
            start.elapsed().as_micros() as u64,
            Ordering::Relaxed,
            Ordering::Relaxed,
        );
        true
    };
    let mut streaming = None;
    let mut build_us = None;
    let mut frames = None;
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
            fps: 60,
            resolution_base: XY::new(1920, 1080),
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
    println!(
        "{}",
        serde_json::json!({
            "mode": mode, "build_us": build_us, "frames": frames,
            "streaming": streaming, "first_progress_us": first.load(Ordering::Relaxed),
            "elapsed_us": start.elapsed().as_micros(),
        })
    );
    Ok(())
}
