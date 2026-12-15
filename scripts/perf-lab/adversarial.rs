mod adapters;

use anyhow::{Result, ensure};
use cap_editor::{
    AudioOutput, EditorFrameFormat, EditorInstance, EditorStartupInputs, PreparingPlaybackSession,
    create_segments_without_audio,
};
use cap_export::{
    ExporterBase,
    mp4::{ExportCompression, Mp4ExportSettings, turbo::TurboOptions},
};
use cap_project::{ClipConfiguration, ClipOffsets, ProjectConfiguration, RecordingMeta, XY};
use std::{
    fs::{self, FileTimes},
    io::Write,
    path::{Path, PathBuf},
    sync::{
        Arc,
        atomic::{AtomicBool, AtomicU32, Ordering},
        mpsc,
    },
    time::Duration,
};

type Preparation = (EditorStartupInputs, Option<PreparingPlaybackSession>);

fn track(root: &Path, stem: &str) -> String {
    let ext = if root.join("audio-input.m4a").is_file() {
        "m4a"
    } else {
        "ogg"
    };
    format!("{stem}.{ext}")
}

fn mutate(root: &Path, mode: &str) -> Result<()> {
    let stem = if mode == "system" {
        "system_audio"
    } else {
        "audio-input"
    };
    let path = root.join(track(root, stem));
    if mode == "missing" {
        fs::remove_file(path)?;
        return Ok(());
    }
    let source = root.join(track(root, "replacement"));
    if !source.exists() {
        return Ok(());
    }
    let old = path.metadata()?;
    let payload = fs::read(&source)?;
    ensure!(old.len() == payload.len() as u64);
    ensure!((payload == fs::read(&path)?) == (mode == "identity"));
    let stamp = old.modified()?;
    if matches!(mode, "rename" | "identity") {
        fs::File::options()
            .write(true)
            .open(&source)?
            .set_times(FileTimes::new().set_modified(stamp))?;
        fs::rename(&source, &path)?;
    } else {
        let mut f = fs::File::options().write(true).open(&path)?;
        f.write_all(&payload)?;
        f.flush()?;
        f.set_times(FileTimes::new().set_modified(stamp))?;
    }
    ensure!(path.metadata()?.modified()? == stamp);
    ensure!(fs::read(&path)? == payload);
    Ok(())
}

#[tokio::main(flavor = "multi_thread", worker_threads = 3)]
async fn main() -> Result<()> {
    let root = PathBuf::from(std::env::args_os().nth(1).unwrap()).canonicalize()?;
    let mode = std::env::args().nth(2).unwrap();
    if mode == "--validate-tail" {
        // Some system CLI versions silently drop corrupt Ogg packets. Ask the
        // actual Cap dependency linked into this executable for the verdict.
        ensure!(root.is_file());
        let direct = cap_editor::AudioLoader::spawn(root, "tail check".into());
        let err = direct
            .get()
            .await
            .err()
            .ok_or_else(|| anyhow::anyhow!("Cap accepted corrupt audio"))?;
        ensure!(err.contains("send-packet"), "{err}");
        println!("corrupt source rejected by Cap at send-packet");
        return Ok(());
    }
    let use_hint = std::env::args().nth(3).unwrap() == "hint";
    ensure!(root.join(".disposable-benchmark").is_file() && root.ends_with("test.cap"));
    let target = root.join("output/result.mp4");
    let mic_name = track(&root, "audio-input");
    ensure!(!target.exists());
    let mut project = ProjectConfiguration {
        clips: vec![ClipConfiguration {
            index: 0,
            offsets: Default::default(),
            offsets_auto_calculated: true,
        }],
        timeline: Some(serde_json::from_value(serde_json::json!({
            "segments":[{"recordingSegment":0,"timescale":1.0,"start":0.0,"end":64.0}],
            "zoomSegments":[]
        }))?),
        ..Default::default()
    };
    project.camera.hide = true;
    project.audio.improve = false;
    project.audio.mute = false;
    project.write(&root)?;
    let meta =
        RecordingMeta::load_for_project(&root).map_err(|e| anyhow::anyhow!(e.to_string()))?;
    let output = Arc::new(AudioOutput::new_headless(Box::new(|_, _| {})));
    let (mut startup, session) = adapters::start(&mode, &meta, output.clone()).await?;
    startup.recordings = Some(Arc::new(
        cap_rendering::ProjectRecordingsMeta::new(&root, meta.studio_meta().unwrap())
            .map_err(anyhow::Error::msg)?,
    ));
    let (tx, rx) = mpsc::channel();
    let editor = Box::pin(EditorInstance::new_with_startup_inputs(
        root.clone(),
        |_| {},
        Box::new(move |_, _| {
            let _ = tx.send(());
        }),
        None,
        EditorFrameFormat::Rgba,
        output,
        startup,
    ))
    .await
    .map_err(anyhow::Error::msg)?;
    if let Some(s) = session.as_ref() {
        editor
            .install_preparing_handoff(&s.handoff_handle())
            .await
            .map_err(anyhow::Error::msg)?;
    }
    editor
        .preview_tx
        .send(Some((0, 30, XY::new(320, 180))))
        .map_err(|_| anyhow::anyhow!("no renderer"))?;
    rx.recv_timeout(Duration::from_secs(45))?;
    ensure!(editor.segment_medias.len() == 1);
    let segment = &editor.segment_medias[0];
    for loader in [&segment.audio, &segment.system_audio] {
        let ready = loader.get().await.map_err(anyhow::Error::msg)?.unwrap();
        ensure!(ready.sample_count() >= 60 * 48_000);
    }
    let mut config = editor.project_config.1.borrow().clone();
    let timeline = config.timeline.as_mut().unwrap();
    let start = if mode == "last" { 61.0 } else { 31.0 };
    let speed = if mode == "retimed" { 1.25 } else { 1.0 };
    timeline.segments[0].start = start;
    timeline.segments[0].end = start + 2.0 * speed;
    timeline.segments[0].timescale = speed;
    if mode == "studio" {
        config.audio.improve = true;
        config.clips[0].offsets = ClipOffsets {
            camera: 0.0,
            mic: 0.125,
            system_audio: -0.0625,
        };
        timeline.segments = serde_json::from_value(serde_json::json!([
          {"recordingSegment":0,"timescale":1.0,"start":31.0,"end":32.0},
          {"recordingSegment":0,"timescale":1.0,"start":32.125,"end":33.125,"volume":0.625}
        ]))?;
    }
    let mut alternative = if matches!(
        mode.as_str(),
        "failed" | "absent" | "pending" | "synthetic" | "swapped" | "closed"
    ) {
        create_segments_without_audio(&meta, meta.studio_meta().unwrap(), false)
            .await
            .map_err(anyhow::Error::msg)?
    } else {
        Vec::new()
    };
    let mut pending = Vec::new();
    if let Some(other) = alternative.first_mut() {
        other.system_audio = segment.system_audio.clone();
        match mode.as_str() {
            "closed" => {
                // The editor may retain asynchronous owners during disposal.
                // Use a separate owner of completed, verified audio to assert
                // only the export builder's lifetime contract.
                for (slot, stem) in [
                    (&mut other.audio, "audio-input"),
                    (&mut other.system_audio, "system_audio"),
                ] {
                    *slot = cap_editor::AudioLoader::spawn_for_playback(
                        root.join(track(&root, stem)),
                        stem.into(),
                    );
                    let pcm = slot.get().await.map_err(anyhow::Error::msg)?.unwrap();
                    ensure!(pcm.sample_count() > 0 && slot.completed_for_export().is_some());
                }
            }
            "swapped" => {
                other.audio = segment.system_audio.clone();
                other.system_audio = segment.audio.clone();
            }
            "failed" => {
                other.audio = cap_editor::AudioLoader::from_result(Err("failed loader".into()))
            }
            "absent" => {}
            _ => pending.push(adapters::replace(&mode, &root, other)?),
        }
    }
    let mut builder = ExporterBase::builder(root.clone())
        .with_config(config)
        .with_output_path(target.clone());
    if use_hint {
        builder = if alternative.is_empty() {
            builder.with_editor_audio(&editor.segment_medias)
        } else {
            builder.with_editor_audio(&alternative)
        };
    }
    let editor = if mode == "closed" {
        let mic = Arc::downgrade(&alternative[0].audio.completed_for_export().unwrap());
        let system = Arc::downgrade(&alternative[0].system_audio.completed_for_export().unwrap());
        drop(alternative);
        editor.dispose().await;
        drop(editor);
        ensure!(
            mic.upgrade().is_none() && system.upgrade().is_none(),
            "builder retained closed segment PCM"
        );
        None
    } else {
        Some(editor)
    };
    if !mode.starts_with("late-") {
        mutate(&root, &mode)?;
    }
    let cancel = Arc::new(AtomicBool::new(mode == "pre-cancel"));
    let prepared = Box::pin(builder.build_for_mp4(cancel)).await;
    drop(pending);
    let mut reused = None;
    let callbacks = Arc::new(AtomicU32::new(0));
    let changed = Arc::new(AtomicBool::new(false));
    let result = match prepared {
        Err(error) => Err(error.to_string()),
        Ok(mut base) => {
            let n = base.reused_audio_tracks();
            reused = Some(n);
            let expected = if !use_hint
                || mode == "retimed"
                || mode == "swapped"
                || mode == "closed"
                || mode.starts_with("managed")
            {
                0
            } else if matches!(
                mode.as_str(),
                "replace"
                    | "identity"
                    | "rename"
                    | "system"
                    | "tail"
                    | "unused"
                    | "synthetic"
                    | "failed"
                    | "absent"
                    | "pending"
            ) {
                1
            } else {
                2
            };
            ensure!(
                n == expected,
                "adopted {n} tracks, expected {expected} for {mode}"
            );
            ensure!(base.uses_streaming_audio() == (mode != "retimed"));
            let frames = base.total_frames(30);
            let settings = Mp4ExportSettings {
                fps: 30,
                resolution_base: XY::new(320, 180),
                compression: ExportCompression::Social,
                custom_bpp: None,
                force_ffmpeg_decoder: false,
                optimize_filesize: false,
            };
            let calls = callbacks.clone();
            let callback_mode = mode.clone();
            let destination = target.clone();
            let edited = changed.clone();
            let folder = root.clone();
            let progress = move |frame| {
                calls.fetch_add(1, Ordering::Relaxed);
                if callback_mode.starts_with("late-")
                    && frame == 2
                    && !edited.swap(true, Ordering::SeqCst)
                {
                    mutate(&folder, &callback_mode).unwrap();
                }
                if matches!(callback_mode.as_str(), "appeared" | "late-preserve") && frame == 2 {
                    fs::write(&destination, b"independent file").unwrap();
                }
                !(callback_mode == "cancel" && frame == 2
                    || callback_mode == "cancel-last" && frame + 1 == frames)
            };
            if mode == "turbo" || mode == "retry" {
                if mode == "retry" {
                    base.fail_turbo_chunk(1);
                }
                Box::pin(settings.export_prepared_turbo(
                    base,
                    TurboOptions {
                        chunks: Some(2),
                        strict: mode == "turbo",
                    },
                    progress,
                ))
                .await
            } else {
                Box::pin(settings.export_prepared(base, progress)).await
            }
        }
    };
    let calls = callbacks.load(Ordering::Relaxed);
    let did_edit = changed.load(Ordering::SeqCst);
    ensure!(did_edit == mode.starts_with("late-"));
    let outcome = match mode.as_str() {
        "late-edit" if use_hint => {
            let err = result.expect_err("a validated source changed during export");
            ensure!(err.contains(mic_name.as_str()), "{err}");
            ensure!(!target.exists() && fs::read_dir(target.parent().unwrap())?.count() == 0);
            "source-changed"
        }
        "late-tail" | "late-preserve" | "tail" | "missing" | "pre-cancel" | "cancel"
        | "cancel-last" | "appeared" => {
            let err = result.expect_err("expected export to fail");
            let appeared = matches!(mode.as_str(), "appeared" | "late-preserve");
            if appeared {
                ensure!(fs::read(&target)? == b"independent file");
            } else {
                ensure!(!target.exists());
            }
            if mode.contains("cancel") {
                ensure!(err.to_ascii_lowercase().contains("cancel"), "{err}");
            } else if mode == "late-tail" {
                ensure!(err.contains(mic_name.as_str()), "{err}");
            } else if mode == "tail" {
                ensure!(
                    err.contains(mic_name.as_str()) && err.contains("send-packet"),
                    "{err}"
                );
            }
            ensure!(fs::read_dir(target.parent().unwrap())?.count() == usize::from(appeared));
            mode.as_str()
        }
        _ => {
            let written = result.map_err(anyhow::Error::msg)?;
            ensure!(written == target && target.is_file());
            ensure!(fs::read_dir(target.parent().unwrap())?.count() == 1);
            "ok"
        }
    };
    if let Some(editor) = editor {
        editor.dispose().await;
    }
    if let Some(s) = session {
        let exit = s.stop_handle().stop_and_wait().await;
        ensure!(!exit.cleanup_failed);
    }
    println!(
        "{}",
        serde_json::json!({
            "case":mode,"mic":mic_name,"with_hint":use_hint,"reused":reused,"outcome":outcome,"callbacks":calls, "changed_during_export":did_edit,
        })
    );
    Ok(())
}
