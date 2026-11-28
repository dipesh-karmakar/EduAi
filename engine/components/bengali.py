import asyncio
import base64
from io import BytesIO
import logging
import os
import re
import statistics
import threading

log = logging.getLogger('engine')

_BENGALI_CHAR = re.compile(r'[\u0980-\u09ff]')
_BENGALI_LETTER = re.compile(r'[\u0985-\u09b9\u09dc-\u09df]')
_MODEL_ID = 'csebuetnlp/banglat5_nmt_bn_en'
_models = None
_models_lock = threading.Lock()


def contains_bengali(text):
    return bool(_BENGALI_CHAR.search(text or ''))


def _decode_image(url):
    header, separator, encoded = url.partition(',')
    if not separator or not header.startswith('data:image/') or ';base64' not in header:
        return None
    return base64.b64decode(encoded, validate=True)


def _group_ocr_lines(results, min_confidence=0.25):
    items = []
    for box, text, confidence in results:
        if confidence < min_confidence or not text.strip():
            continue
        xs = [point[0] for point in box]
        ys = [point[1] for point in box]
        items.append({
            'x': min(xs),
            'y': sum(ys) / len(ys),
            'height': max(ys) - min(ys),
            'text': text.strip(),
        })

    if not items:
        return []

    tolerance = max(8, statistics.median(item['height'] for item in items) * 0.55)
    rows = []
    for item in sorted(items, key=lambda value: value['y']):
        if rows and abs(item['y'] - rows[-1]['y']) <= tolerance:
            row = rows[-1]
            row['items'].append(item)
            row['y'] = sum(part['y'] for part in row['items']) / len(row['items'])
        else:
            rows.append({'y': item['y'], 'items': [item]})

    gaps = [rows[i]['y'] - rows[i - 1]['y'] for i in range(1, len(rows))]
    typical_gap = statistics.median(gaps) if gaps else 0
    lines = []
    for index, row in enumerate(rows):
        if index and typical_gap and row['y'] - rows[index - 1]['y'] > typical_gap * 1.65:
            lines.append('')
        text = ' '.join(part['text'] for part in sorted(row['items'], key=lambda value: value['x']))
        lines.append(re.sub(r'\s+([,!.?;:।॥])', r'\1', text))
    return lines


def _bengali_text_bounds(results, image_size, min_confidence=0.25):
    points = [
        point
        for box, text, confidence in results
        if confidence >= min_confidence and _BENGALI_LETTER.search(text)
        for point in box
    ]
    if not points:
        return None

    width, height = image_size
    left = min(point[0] for point in points)
    top = min(point[1] for point in points)
    right = max(point[0] for point in points)
    bottom = max(point[1] for point in points)
    horizontal_padding = max(12, int((right - left) * 0.05))
    vertical_padding = max(12, int((bottom - top) * 0.02))
    return (
        max(0, int(left) - horizontal_padding),
        max(0, int(top) - vertical_padding),
        min(width, int(right) + horizontal_padding),
        min(height, int(bottom) + vertical_padding),
    )


def _read_image_lines(reader, image_bytes):
    import numpy as np
    from PIL import Image

    initial_results = reader.readtext(image_bytes, detail=1, paragraph=False)
    with Image.open(BytesIO(image_bytes)) as source:
        image = source.convert('RGB')
        bounds = _bengali_text_bounds(initial_results, image.size)
        if bounds is None:
            return _group_ocr_lines(initial_results)

        crop = image.crop(bounds)
        crop = crop.resize(
            (crop.width * 2, crop.height * 2),
            Image.Resampling.LANCZOS,
        )

    refined_results = reader.readtext(
        np.asarray(crop),
        detail=1,
        paragraph=False,
        mag_ratio=1.5,
        canvas_size=3000,
    )
    refined_bengali = [
        result for result in refined_results
        if _BENGALI_LETTER.search(result[1])
    ]
    if refined_bengali:
        return _group_ocr_lines(refined_bengali)
    return _group_ocr_lines(initial_results)


def _load_models():
    global _models
    if _models is not None:
        return _models
    with _models_lock:
        if _models is None:
            import easyocr
            import torch
            from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

            cache_dir = os.environ.get('EDUAI_MODEL_CACHE', '/app/models/eduai-vision')
            torch.set_num_threads(4)
            reader = easyocr.Reader(
                ['bn', 'en'],
                gpu=False,
                model_storage_directory=os.path.join(cache_dir, 'easyocr'),
                verbose=False,
            )
            tokenizer = AutoTokenizer.from_pretrained(
                _MODEL_ID,
                use_fast=False,
                cache_dir=os.path.join(cache_dir, 'huggingface'),
            )
            model = AutoModelForSeq2SeqLM.from_pretrained(
                _MODEL_ID,
                cache_dir=os.path.join(cache_dir, 'huggingface'),
            )
            model.eval()
            _models = reader, tokenizer, model, torch
    return _models


def _read_and_translate(image_bytes):
    reader, tokenizer, model, torch = _load_models()
    lines = []
    for image in image_bytes:
        lines.extend(_read_image_lines(reader, image))

    if not any(contains_bengali(line) for line in lines):
        return None

    source_lines = [line for line in lines if line]
    encoded = tokenizer(
        source_lines,
        return_tensors='pt',
        padding=True,
        truncation=True,
        max_length=128,
    )
    with torch.inference_mode():
        generated = model.generate(**encoded, num_beams=4, max_length=128)
    translations = tokenizer.batch_decode(generated, skip_special_tokens=True)

    translated_lines = []
    translation_index = 0
    for line in lines:
        if line:
            translated_lines.append(translations[translation_index])
            translation_index += 1
        else:
            translated_lines.append('')

    return lines, translated_lines


class BengaliProcessor:
    async def enrich(self, images, observations):
        if not contains_bengali(observations):
            return observations

        image_bytes = [_decode_image(url) for url in images]
        available_images = [image for image in image_bytes if image is not None]
        if not available_images:
            log.warning('Bengali OCR skipped because no inline image data was available')
            return (
                observations
                + '\n\nThe local Bengali OCR could not access this image format; '
                + 'the transcription above may contain errors.'
            )

        result = await asyncio.to_thread(_read_and_translate, available_images)
        if result is None:
            log.warning('Bengali OCR did not detect readable Bengali text')
            return (
                observations
                + '\n\nThe local Bengali OCR did not find readable Bengali text; '
                + 'the transcription above may contain errors.'
            )

        lines, translations = result
        log.info('bengali_image_read recognized_lines=%s', sum(bool(line) for line in lines))
        return (
            'Draft Bengali OCR transcript (low-confidence text omitted; verify uncertain words):\n'
            + '\n'.join(lines)
            + '\n\nUnverified local Bengali-to-English machine translations (may be incorrect):\n'
            + '\n'.join(translations)
            + '\n\nThe OCR and translations may contain errors. Do not treat a nonsensical translation as meaning; '
            'flag that line and ask for corrected text instead of guessing.'
            + '\n\nSecondary visual observations (not authoritative for Bengali wording):\n'
            + observations
        )


def build(config, parts):
    return BengaliProcessor()
