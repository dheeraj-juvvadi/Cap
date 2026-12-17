use cap_audio::{AudioChunk, AudioData, AudioStream, AudioStreamError, ChunkRead};
use std::{sync::mpsc, thread};

const CHUNK_SAMPLES: usize = AudioData::SAMPLE_RATE as usize;
const QUEUED_CHUNKS: usize = 3;

pub(super) enum ReadAheadPlan {
    Continuous,
    Through(u64),
}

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

    fn next(&mut self, frames: usize, consume: impl FnOnce(&[f32])) -> bool {
        let Some(chunk) = self
            .pending
            .take()
            .or_else(|| self.worker.as_ref()?.0.recv().ok())
        else {
            return false;
        };
        let channels = usize::from(self.channels);
        let start = (self.position - chunk.source_start_sample) as usize * channels;
        let end = (start + frames * channels).min(chunk.samples.len());
        consume(&chunk.samples[start..end]);
        self.position += ((end - start) / channels) as u64;
        if end < chunk.samples.len() {
            self.pending = Some(chunk);
        }
        true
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

    pub(super) fn prefetch(self, plan: ReadAheadPlan) -> std::io::Result<Self> {
        let Self::Inline(mut source) = self else {
            return Ok(self);
        };
        let channels = source.channels();
        let position = source.position();
        // Count interleaved samples so stereo and mono use the same space.
        // One chunk in use, three queued and one decoding cost at most 960 kB.
        let chunk_frames = CHUNK_SAMPLES / usize::from(channels);
        let (tx, rx) = mpsc::sync_channel(QUEUED_CHUNKS);
        let decoder = thread::Builder::new()
            .name("export-decode".into())
            .spawn(move || {
                while let ChunkRead::Chunk(chunk) = source.read_chunk(chunk_frames)? {
                    if tx.send(chunk).is_err() {
                        break;
                    }
                    if let ReadAheadPlan::Through(end) = plan
                        && source.position() >= end
                    {
                        source.validate_to_end()?;
                        break;
                    }
                }
                Ok(source)
            })?;
        Ok(Self::Buffered(ReadAhead {
            channels,
            position,
            pending: None,
            worker: Some((rx, decoder)),
        }))
    }

    pub(super) fn read_samples(
        &mut self,
        frames: usize,
        consume: impl FnOnce(&[f32]),
    ) -> Result<bool, AudioStreamError> {
        match self {
            Self::Inline(source) => match source.read_chunk(frames)? {
                ChunkRead::Chunk(chunk) => {
                    consume(&chunk.samples);
                    Ok(true)
                }
                ChunkRead::Eof { .. } => Ok(false),
            },
            Self::Buffered(buffer) => {
                if buffer.next(frames, consume) {
                    return Ok(true);
                }
                let source = buffer.join()?;
                if source.position() != buffer.position {
                    return Err(AudioStreamError {
                        stage: "read-ahead",
                        detail: "Audio request exceeded the selected source range".into(),
                        next_sample: buffer.position,
                    });
                }
                *self = Self::Inline(source);
                Ok(false)
            }
        }
    }

    pub(super) fn validate_to_end(&mut self) -> Result<u64, AudioStreamError> {
        match self {
            Self::Inline(source) => source.validate_to_end(),
            Self::Buffered(buffer) => {
                let mut source = buffer.join()?;
                let result = source.validate_to_end();
                *self = Self::Inline(source);
                result
            }
        }
    }
}
