from celery import shared_task
from django.core.files.storage import default_storage
from .models import TranscriptionTask
import boto3
from botocore.client import Config
from pyannote.audio import Pipeline
from faster_whisper import WhisperModel
import tempfile
import os
import requests
from loguru import logger
import torchaudio
import asyncio
import concurrent.futures
import time
from collections import defaultdict

class AsyncAudioProcessor:
    def __init__(self, model_size="large-v3", auth_token="", max_workers=2):
        self.model_size = model_size
        self.auth_token = auth_token
        self.max_workers = max_workers
        self.executor = concurrent.futures.ThreadPoolExecutor(max_workers=max_workers)
    
    async def transcribe_audio(self, audio_file):
        def _transcribe():
            logger.info("Starting transcription...")
            model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
            segments_raw, info = model.transcribe(audio_file, word_timestamps=True)
            
            words = []
            for seg_chunk in segments_raw:
                for word in seg_chunk.words:
                    words.append({
                        'word': word.word.strip(),
                        'start': round(word.start, 2),
                        'end': round(word.end, 2)
                    })
            
            logger.info("Transcription completed!")
            return words, info
        
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(self.executor, _transcribe)
    
    async def diarize_audio(self, audio_file):
        def _diarize():
            logger.info("Starting speaker diarization...")
            pipeline = Pipeline.from_pretrained(
                "pyannote/speaker-diarization-3.1",
                use_auth_token=self.auth_token
            )
            
            diarization = pipeline(audio_file)
            speaker_map = {}
            speaker_count = 0
            speaker_segments = []
            for turn, _, speaker in diarization.itertracks(yield_label=True):
                if speaker not in speaker_map:
                    speaker_count += 1
                    speaker_map[speaker] = f"speaker_{speaker_count}"
                    
                speaker_segments.append({
                    'start': round(turn.start, 2),
                    'end': round(turn.end, 2),
                    'speaker': speaker_map[speaker]
                })
            
            speaker_segments.sort(key=lambda x: x['start'])
            logger.info("Speaker diarization completed!")
            return speaker_segments
        
        loop = asyncio.get_event_loop()
        return await loop.run_in_executor(self.executor, _diarize)
    
    def find_speaker_for_word(self, word_start, word_end, speaker_segments):
        best_speaker = "speaker_unknown"
        max_overlap = 0
        
        for segment in speaker_segments:
            overlap_start = max(word_start, segment['start'])
            overlap_end = min(word_end, segment['end'])
            overlap = max(0, overlap_end - overlap_start)
            
            if overlap > max_overlap:
                max_overlap = overlap
                best_speaker = segment['speaker']
        
        return best_speaker
    
    async def process_audio(self, audio_file):
        """Main async processing function."""
        start_time = time.time()
        
        # Run transcription and diarization
        logger.info("Starting parallel processing...")
        transcription_task = asyncio.create_task(self.transcribe_audio(audio_file))
        diarization_task = asyncio.create_task(self.diarize_audio(audio_file))
        
        # Wait for both tasks to complete
        words, info = await transcription_task
        speaker_segments = await diarization_task
        
        parallel_time = time.time() - start_time
        logger.info(f"Parallel processing completed in {parallel_time:.2f} seconds")
        
        # Assign speakers to words
        logger.info("Assigning speakers to words...")
        transcript = []
        for word_info in words:
            speaker = self.find_speaker_for_word(
                word_info['start'], 
                word_info['end'], 
                speaker_segments
            )
            
            transcript.append({
                "word": word_info['word'],
                "start": word_info['start'],
                "end": word_info['end'],
                "speaker": speaker
            })
        
        # Calculate speaker statistics
        speaker_times = defaultdict(float)
        logger.info("Calculating speaker statistics...")
        for segment in speaker_segments:
            duration = segment['end'] - segment['start']
            speaker_times[segment['speaker']] += duration
        
        speakers = []
        for speaker_id, total_time in speaker_times.items():
            speakers.append({
                "id": speaker_id,
                "total_sec": round(total_time, 1)
            })
        
        speakers.sort(key=lambda x: x['total_sec'], reverse=True)
        
        # Calculate confidence
        confidence = round(info.language_probability, 2)

        
        result = {
            "language": info.language,
            "duration_sec": round(info.duration, 1),
            "transcript": transcript,
            "speakers": speakers,
            "confidence": confidence
        }
        
        return result
    
    def __del__(self):
        if hasattr(self, 'executor'):
            self.executor.shutdown(wait=False)    

@shared_task()
def transcribe_audio_task(task_id):
    task = TranscriptionTask.objects.get(id=task_id)
    task.status = 'PROCESSING'
    task.save()

    # Initialize S3 client for MinIO
    # s3_client = boto3.client('s3',
    #     endpoint_url='http://minio:9000',
    #     aws_access_key_id='minioadmin',
    #     aws_secret_access_key='minioadmin',
    #     config=Config(signature_version='s3v4'),
    # )

    # Get the audio file from the task
    audio_path = None
    if task.audio_file:
        # Save the file to a temporary location
        with tempfile.NamedTemporaryFile(delete=False, suffix='.wav') as tmp_file:
            for chunk in task.audio_file.chunks():
                tmp_file.write(chunk)
            audio_path = tmp_file.name
        logger.info(f"Save temporary audio file successfully")
    elif task.audio_url:
        # Download from URL
        response = requests.get(task.audio_url)
        with tempfile.NamedTemporaryFile(delete=False, suffix='.wav') as tmp_file:
            tmp_file.write(response.content)
            audio_path = tmp_file.name
        logger.info(f"Save temporary audio url successfully")
    else:
        raise ValueError("No audio file or URL provided")

    processor = AsyncAudioProcessor(model_size="large-v3", auth_token=os.getenv("HF_TOKEN"))

    try:
        result = asyncio.run(processor.process_audio(audio_path))

        print(result)
        task.result = result
        task.status = 'SUCCESS'
        task.save()

        # Clean up temporary file
        if audio_path:
            os.unlink(audio_path)
        # return result

    finally:
        # Clean up executor
        if hasattr(processor, 'executor'):
            processor.executor.shutdown(wait=True)

        # # Clean up temporary file
        # if audio_path:
        #     os.unlink(audio_path)
    
        logger.info("Cleaned up executor")