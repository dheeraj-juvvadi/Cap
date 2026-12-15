use crate::Preparation;
use cap_editor::{AudioOutput, SegmentMedia};
use cap_project::RecordingMeta;
use std::{path::Path, sync::Arc};

pub async fn start(_: &str, _: &RecordingMeta, _: Arc<AudioOutput>) -> anyhow::Result<Preparation> {
    Ok(Default::default())
}

pub fn replace(_: &str, _: &Path, _: &mut SegmentMedia) -> anyhow::Result<Option<()>> {
    anyhow::bail!("requires the desktop test adapter")
}
