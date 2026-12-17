use cap_audio::{AudioChunk, AudioStream, AudioStreamError, ChunkRead};
use std::{sync::mpsc, thread};

const READ_AHEAD_FRAMES: usize = 48_000;

pub(super) enum TrackSource {
    Inline(Box<AudioStream>),
    Buffered(ReadAhead),
}

type Decoder = thread::JoinHandle<Result<Box<AudioStream>, AudioStreamError>>;

pub(super) struct ReadAhead {
    channels: u16,
    position: u64,
    pending: Option<AudioChunk>,
    worker: Option<(mpsc::Receiver<AudioChunk>, Decoder)>,
}

impl ReadAhead {
    fn join(&mut self) -> Result<Box<AudioStream>, AudioStreamError> {
        let stopped = || AudioStreamError {
            stage: "read-ahead",
            detail: "Audio decoder stopped unexpectedly".into(),
            next_sample: self.position,
        };
        let (receiver, worker) = self.worker.take().ok_or_else(stopped)?;
        // The decoder may be blocked sending into a full queue.
        drop(receiver);
        worker.join().map_err(|_| stopped())?
    }
}

impl Drop for ReadAhead {
    fn drop(&mut self) {
        if self.worker.is_some() {
            let _ = self.join();
        }
    }
}

impl TrackSource {
    pub(super) fn channels(&self) -> u16 {
        match self {
            Self::Inline(source) => source.channels(),
            Self::Buffered(buffer) => buffer.channels,
        }
    }

    pub(super) fn position(&self) -> u64 {
        match self {
            Self::Inline(source) => source.position(),
            Self::Buffered(buffer) => buffer.position,
        }
    }

    pub(super) fn start_read_ahead(&mut self) -> std::io::Result<()> {
        if let Self::Inline(source) = self {
            let buffer = ReadAhead {
                channels: source.channels(),
                position: source.position(),
                pending: None,
                worker: None,
            };
            let Self::Inline(mut source) = std::mem::replace(self, Self::Buffered(buffer)) else {
                unreachable!()
            };
            // At most one chunk in the consumer, three queued and one decoding.
            let (tx, rx) = mpsc::sync_channel(3);
            let worker = thread::Builder::new()
                .name("export-decode".into())
                .spawn(move || {
                    while let ChunkRead::Chunk(chunk) = source.read_chunk(READ_AHEAD_FRAMES)? {
                        if tx.send(chunk).is_err() {
                            break;
                        }
                    }
                    Ok(source)
                })?;
            let Self::Buffered(buffer) = self else {
                unreachable!()
            };
            buffer.worker = Some((rx, worker));
        }
        Ok(())
    }

    pub(super) fn read_chunk(&mut self, frames: usize) -> Result<ChunkRead, AudioStreamError> {
        if let Self::Buffered(buffer) = self {
            if buffer.pending.is_none() {
                buffer.pending = buffer.worker.as_ref().and_then(|(rx, _)| rx.recv().ok());
            }
            if let Some(chunk) = &buffer.pending {
                let channels = usize::from(buffer.channels);
                let start = (buffer.position - chunk.source_start_sample) as usize * channels;
                let end = (start + frames * channels).min(chunk.samples.len());
                let output = AudioChunk {
                    source_start_sample: buffer.position,
                    channels: buffer.channels,
                    samples: chunk.samples[start..end].to_vec(),
                };
                buffer.position += ((end - start) / channels) as u64;
                if end == chunk.samples.len() {
                    buffer.pending = None;
                }
                return Ok(ChunkRead::Chunk(output));
            }
            *self = Self::Inline(buffer.join()?);
        }
        let Self::Inline(source) = self else {
            unreachable!()
        };
        source.read_chunk(frames)
    }

    pub(super) fn validate_to_end(&mut self) -> Result<u64, AudioStreamError> {
        if let Self::Buffered(buffer) = self {
            *self = Self::Inline(buffer.join()?);
        }
        let Self::Inline(source) = self else {
            unreachable!()
        };
        source.validate_to_end()
    }
}
