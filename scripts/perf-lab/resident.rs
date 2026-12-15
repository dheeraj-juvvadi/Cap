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

#[tokio::main(flavor = "multi_thread", worker_threads = 3)]
async fn main() -> anyhow::Result<()> {
    let project = PathBuf::from(std::env::args_os().nth(1).unwrap());
    anyhow::ensure!(project.join(".disposable-benchmark").is_file());
    let height: u32 = std::env::var("BENCH_HEIGHT")?.parse()?;
    let turbo = std::env::var("BENCH_TURBO")? == "1";
    let output = project.join("output/result.mp4");
    let replacing = output.exists();
    let (tx, rx) = mpsc::channel();
    let open = Instant::now();
    let editor = EditorInstance::new_with_audio_output(
        project.clone(),
        |_| {},
        Box::new(move |_: EditorFrameOutput, _: FrameLayout| {
            let _ = tx.send(elapsed_ms(open));
        }),
        None,
        Arc::new(AudioOutput::new_headless(Box::new(|_, _| {}))),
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
    for seg in editor.segment_medias.iter() {
        for loader in [&seg.audio, &seg.system_audio] {
            let completed = loader
                .get()
                .await
                .map_err(|e| anyhow::anyhow!(e.to_string()))?;
            let data = completed.ok_or_else(|| anyhow::anyhow!("expected two source tracks"))?;
            sample_counts.push(data.sample_count());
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
    let start = Instant::now();
    let builder = ExporterBase::builder(project)
        .with_config(config)
        .with_output_path(output.clone());
    let base = builder
        .build_for_mp4(Arc::new(AtomicBool::new(false)))
        .await
        .map_err(|e| anyhow::anyhow!(e.to_string()))?;
    let prepare_ms = elapsed_ms(start);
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
    anyhow::ensure!(result == output);
    println!(
        "{}",
        serde_json::json!({
            "open_ms":open_ms, "preview_ms":preview_ms, "ready_ms":ready_ms,
            "prepare_ms":prepare_ms, "first_ms":first.load(Ordering::Relaxed) as f64 / 1000.,
            "total_ms":total_ms, "end_to_end_ms":end_to_end_ms, "samples":sample_counts,
            "frames":nframes, "streaming":streaming,"replacing":replacing, "height":height, "turbo":turbo
        })
    );
    editor.dispose().await;
    Ok(())
}
