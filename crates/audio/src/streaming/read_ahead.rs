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
    active: Option<(mpsc::Receiver<Vec<f32>>, Worker)>,
    cancellation: Arc<StreamCancellation>,
}

fn stopped(position: u64) -> AudioStreamError {
    AudioStreamError {
        stage: "read-ahead",
        detail: "Audio decoder stopped unexpectedly".into(),
        next_sample: position,
    }
}

impl AudioStream {
    /// Decode ahead of a sequential consumer. If the end of its source range
    /// is known, start validating the unused tail after sending that range.
    pub fn start_read_ahead(&mut self, through: Option<u64>) {
        if matches!(self.decoder, Decoder::Buffered(_)) {
            return;
        }
        // Keep the decoder on this thread if the OS cannot start another worker.
        let (send_source, receive_source) = mpsc::sync_channel::<Self>(1);
        let (tx, rx) = mpsc::sync_channel(3);
        let Ok(worker) = thread::Builder::new()
            .name("export-decode".into())
            .spawn(move || {
                let source = receive_source.recv().map_err(|_| stopped(0))?;
                source.decode_ahead(tx, through)
            })
        else {
            return;
        };
        let reader = ReadAhead {
            active: Some((rx, worker)),
            cancellation: self.cancellation.clone(),
        };
        let mut buffered = Self::new(
            Decoder::Buffered(reader),
            self.channels,
            self.cancellation.clone(),
        );
        buffered.position = self.position;
        if let Err(mpsc::SendError(original)) = send_source.send(std::mem::replace(self, buffered))
        {
            if let Decoder::Buffered(reader) = &mut self.decoder {
                let _ = reader.join(self.position);
            }
            *self = original;
        }
    }

    fn decode_ahead(
        mut self,
        tx: mpsc::SyncSender<Vec<f32>>,
        through: Option<u64>,
    ) -> Result<(Self, bool), AudioStreamError> {
        // Up to three queued 192 kB blocks, plus one decoding and one in use.
        let frames = MAX_CHUNK_FRAMES / usize::from(self.channels);
        while let ChunkRead::Chunk(chunk) = self.read_chunk(frames)? {
            if tx.send(chunk.samples).is_err() {
                break;
            }
            if through.is_some_and(|end| self.position >= end) {
                let sent = self.position;
                let validated = self.validate_to_end()?;
                return Ok((self, validated > sent));
            }
        }
        Ok((self, false))
    }
}

impl ReadAhead {
    pub(super) fn is_running(&self) -> bool {
        self.active.is_some()
    }

    pub(super) fn next(&mut self, position: u64) -> Result<Option<Vec<f32>>, Failure> {
        if let Some((receiver, _)) = &self.active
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
        let (receiver, worker) = self.active.take().ok_or_else(|| stopped(position))?;
        // Disconnect first to release a decoder blocked sending into a full queue.
        drop(receiver);
        worker.join().map_err(|_| stopped(position))?
    }
}

impl Drop for ReadAhead {
    fn drop(&mut self) {
        if self.is_running() {
            self.cancellation.abandoned.store(true, Ordering::Relaxed);
            let _ = self.join(0);
        }
    }
}
