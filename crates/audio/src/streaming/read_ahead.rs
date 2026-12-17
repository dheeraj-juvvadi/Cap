use super::{
    AudioStream, AudioStreamError, ChunkRead, Decoder, Failure, MAX_CHUNK_FRAMES,
    StreamCancellation,
};
use std::{
    sync::{Arc, atomic::Ordering, mpsc},
    thread,
};

type Worker = thread::JoinHandle<Result<(AudioStream, bool), AudioStreamError>>;

pub(super) struct ReadAhead {
    receiver: Option<mpsc::Receiver<Vec<f32>>>,
    worker: Option<Worker>,
    cancellation: Arc<StreamCancellation>,
}

impl AudioStream {
    /// Decode ahead of a sequential consumer. If the end of its source range
    /// is known, start validating the unused tail after sending that range.
    pub fn start_read_ahead(&mut self, through: Option<u64>) -> std::io::Result<()> {
        if matches!(self.decoder, Decoder::Buffered(_)) {
            return Ok(());
        }
        // Bound interleaved samples, so mono and stereo use the same memory.
        // At most one block in use, three queued, and one decoding (960 kB).
        let frames = MAX_CHUNK_FRAMES / usize::from(self.channels);
        let (tx, rx) = mpsc::sync_channel(3);
        let reader = ReadAhead {
            receiver: Some(rx),
            worker: None,
            cancellation: self.cancellation.clone(),
        };
        let mut buffered = Self::new(
            Decoder::Buffered(reader),
            self.channels,
            self.cancellation.clone(),
        );
        buffered.position = self.position;
        let mut source = std::mem::replace(self, buffered);
        let Decoder::Buffered(reader) = &mut self.decoder else {
            unreachable!()
        };
        reader.worker = Some(thread::Builder::new().name("export-decode".into()).spawn(
            move || {
                while let ChunkRead::Chunk(chunk) = source.read_chunk(frames)? {
                    if tx.send(chunk.samples).is_err() {
                        break;
                    }
                    if through.is_some_and(|end| source.position() >= end) {
                        let sent = source.position();
                        let validated = source.validate_to_end()?;
                        return Ok((source, validated > sent));
                    }
                }
                Ok((source, false))
            },
        )?);
        Ok(())
    }
}

impl ReadAhead {
    pub(super) fn is_running(&self) -> bool {
        self.worker.is_some()
    }

    pub(super) fn next(&mut self, position: u64) -> Result<Option<Vec<f32>>, Failure> {
        if let Some(receiver) = &self.receiver
            && let Ok(samples) = receiver.recv()
        {
            return Ok(Some(samples));
        }
        let (_, skipped_tail) = self.join(position).map_err(|error| Failure {
            stage: error.stage,
            detail: error.detail,
        })?;
        if skipped_tail {
            return Err(Failure {
                stage: "read-ahead",
                detail: "Audio request exceeded the selected source range".into(),
            });
        }
        Ok(None)
    }

    pub(super) fn join(&mut self, position: u64) -> Result<(AudioStream, bool), AudioStreamError> {
        // Disconnect first to release a decoder blocked sending into a full queue.
        self.receiver.take();
        self.worker
            .take()
            .and_then(|worker| worker.join().ok())
            .unwrap_or_else(|| {
                Err(AudioStreamError {
                    stage: "read-ahead",
                    detail: "Audio decoder stopped unexpectedly".into(),
                    next_sample: position,
                })
            })
    }
}

impl Drop for ReadAhead {
    fn drop(&mut self) {
        if self.worker.is_some() {
            self.cancellation.abandoned.store(true, Ordering::Relaxed);
            let _ = self.join(0);
        }
    }
}
