use crate::{Preparation, track};
use anyhow::{Result, ensure};
use cap_audio::{AudioChunk, AudioData, ManagedAudioInput, ProgressiveAudioTestProducer};
use cap_editor::{
    AudioLoader, AudioOutput, EditorStartupInputs, PreparingAudioSegmentInput,
    PreparingPlaybackOptions, PreparingPlaybackSession, PreparingPreviewInput,
    PreparingPreviewSegment, SegmentMedia,
};
use cap_enc_ffmpeg::RelocatableSource;
use cap_project::{ClipConfiguration, ProjectConfiguration, RecordingMeta, XY};
use cap_rendering::{FrozenRecordedCursorAssets, ManagedSegmentVideoInput, ManagedVideoTrackInput};
use std::{path::Path, sync::Arc, time::Duration};

pub async fn start(
    mode: &str,
    meta: &RecordingMeta,
    output: Arc<AudioOutput>,
) -> Result<Preparation> {
    if !mode.starts_with("managed") {
        return Ok(Default::default());
    }
    let source = RelocatableSource::new(meta.project_path.clone())?;
    let screen = ManagedVideoTrackInput::new(source.clone(), vec!["display.mp4".into()])?;
    let video = ManagedSegmentVideoInput::new(0, meta.studio_meta().unwrap(), screen, None)?;
    let project = ProjectConfiguration {
        clips: vec![ClipConfiguration {
            index: 0,
            offsets: Default::default(),
            offsets_auto_calculated: true,
        }],
        timeline: Some(serde_json::from_value(serde_json::json!({
            "segments":[{"recordingSegment":0,"start":0.0,"end":64.0,"timescale":1.0}],
            "zoomSegments":[]
        }))?),
        ..Default::default()
    };
    let session = PreparingPlaybackSession::spawn(
        PreparingPreviewInput {
            recording_meta: meta.clone(),
            project,
            segments: vec![PreparingPreviewSegment {
                video,
                cursor: Default::default(),
            }],
            cursor_assets: FrozenRecordedCursorAssets::new([])?,
        },
        vec![PreparingAudioSegmentInput {
            mic: Some(ManagedAudioInput::new(
                source.clone(),
                track(&meta.project_path, "audio-input").into(),
            )?),
            system_audio: Some(ManagedAudioInput::new(
                source,
                track(&meta.project_path, "system_audio").into(),
            )?),
            timing_repair: Default::default(),
        }],
        PreparingPlaybackOptions {
            preview: Default::default(),
            fps: 30,
            resolution: XY::new(320, 180),
        },
        output,
        Box::new(|_, _, _| {}),
    )
    .map_err(anyhow::Error::msg)?;
    let handoff = session.handoff_handle();
    let cache = tokio::time::timeout(Duration::from_secs(45), handoff.take_completed_audio())
        .await?
        .map_err(anyhow::Error::msg)?;
    // Model the real stop transition. The temporary, fragmented M4A already
    // decoded by the managed session is replaced by Cap's finalized remux.
    if mode == "managed-remux" {
        for stem in ["audio-input", "system_audio"] {
            let before = meta.project_path.join(format!("{stem}.m4a"));
            let after = meta.project_path.join(format!("final-{stem}.m4a"));
            ensure!(before.is_file() && after.is_file());
            std::fs::rename(after, before)?;
        }
    }
    Ok((
        EditorStartupInputs {
            recordings: None,
            completed_audio: Some(cache),
        },
        Some(session),
    ))
}

pub fn replace(
    mode: &str,
    root: &Path,
    other: &mut SegmentMedia,
) -> Result<Option<ProgressiveAudioTestProducer>> {
    if mode == "pending" {
        let (loader, producer) = ProgressiveAudioTestProducer::new();
        producer
            .append(AudioChunk {
                source_start_sample: 0,
                channels: 1,
                samples: vec![0.25; 32_768],
            })
            .map_err(anyhow::Error::msg)?;
        other.audio = loader;
        Ok(Some(producer))
    } else {
        ensure!(mode == "synthetic");
        let unrelated = AudioData::from_file(root.join(track(root, "different")))
            .map_err(anyhow::Error::msg)?;
        other.audio = AudioLoader::ready(Some(Arc::new(unrelated)));
        Ok(None)
    }
}
