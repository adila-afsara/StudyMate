"""Independent handwritten-note RAG using the same E5, chunking and FAISS algorithms.

Existing StudyMate indexes are never opened or modified by this module.
If desired, later replace the helper implementations with imports from the
original StudyMate modules to share the model instance as well.
"""
import json
import os
import re
import shutil
import uuid
from functools import lru_cache
from pathlib import Path

import faiss
import numpy as np
from django.conf import settings

CHUNK_SIZE = 1000
OVERLAP = 200
EMBEDDING_MODEL = 'intfloat/multilingual-e5-base'


def split_text_into_chunks(text, chunk_size=CHUNK_SIZE, overlap=OVERLAP):
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError('Chunk size must be positive and overlap must be smaller.')
    text = ' '.join(text.split())
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        if text[start:end]:
            chunks.append(text[start:end])
        if end == len(text):
            break
        start = end - overlap
    return chunks


@lru_cache(maxsize=1)
def embedding_model():
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(EMBEDDING_MODEL)


def generate_embeddings(chunks):
    return embedding_model().encode(
        ['passage: ' + chunk for chunk in chunks],
        normalize_embeddings=True, convert_to_numpy=True,
    )


def generate_query_embedding(question):
    return embedding_model().encode(
        ['query: ' + question],
        normalize_embeddings=True, convert_to_numpy=True,
    )


def create_faiss_index(embeddings):
    vectors = np.asarray(embeddings, dtype='float32')
    if vectors.ndim != 2 or vectors.shape[0] == 0:
        raise ValueError('No valid embeddings to index.')
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)
    return index


def search_faiss(index, query_embedding, chunks, top_k=3):
    query = np.asarray(query_embedding, dtype='float32').reshape(1, -1)
    if index.ntotal != len(chunks):
        raise ValueError('Index and chunk counts do not match.')
    if index.ntotal == 0:
        return []
    scores, indices = index.search(query, min(top_k, index.ntotal))
    return [
        {'chunk': chunks[int(i)], 'score': float(s), 'chunk_number': int(i) + 1}
        for s, i in zip(scores[0], indices[0]) if i >= 0
    ]


def note_index_dir(user_id, note_id):
    # Both IDs come from the authenticated database, never from user-controlled paths.
    return Path(settings.MEDIA_ROOT) / 'handwritten_indexes' / f'user_{int(user_id)}' / f'note_{int(note_id)}'


def parse_pages(text):
    """Return (page_number, text) preserving Gemini's '--- Page N ---' markers.

    Text before a marker is retained on page 1. For single images, all text is page 1.
    """
    pattern = re.compile(r'^\s*---\s*Page\s+(\d+)\s*---\s*$', flags=re.I | re.M)
    matches = list(pattern.finditer(text))
    if not matches:
        return [(1, text)]
    pages = []
    prefix = text[:matches[0].start()].strip()
    if prefix:
        pages.append((1, prefix))
    for n, match in enumerate(matches):
        start = match.end()
        end = matches[n + 1].start() if n + 1 < len(matches) else len(text)
        body = text[start:end].strip()
        if body:
            pages.append((int(match.group(1)), body))
    return pages or [(1, text)]


def save_note_index(user_id, note_id, corrected_text):
    """Build isolated FAISS files and aligned citation metadata, then publish atomically."""
    chunks, metadata = [], []
    for page_number, page_text in parse_pages(corrected_text):
        for page_chunk in split_text_into_chunks(page_text):
            chunks.append(page_chunk)
            metadata.append({'page': page_number, 'chunk_number': len(chunks)})
    if not chunks:
        raise ValueError('The note contains no usable text.')
    vectors = generate_embeddings(chunks)
    index = create_faiss_index(vectors)
    folder = note_index_dir(user_id, note_id)
    folder.parent.mkdir(parents=True, exist_ok=True)
    # Build completely before moving to the visible path.
    temp = folder.parent / f'.note_{int(note_id)}_{uuid.uuid4().hex}'
    temp.mkdir()
    try:
        faiss.write_index(index, str(temp / 'index.faiss'))
        (temp / 'chunks.json').write_text(json.dumps(chunks, ensure_ascii=False, indent=2), encoding='utf-8')
        (temp / 'metadata.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding='utf-8')
        if folder.exists():
            raise FileExistsError('This note already has an index; create a new note to re-index.')
        os.replace(temp, folder)
    finally:
        if temp.exists():
            shutil.rmtree(temp)
    return len(chunks)


def retrieve_note_chunks(user_id, note_id, question, top_k=3):
    folder = note_index_dir(user_id, note_id)
    index = faiss.read_index(str(folder / 'index.faiss'))
    chunks = json.loads((folder / 'chunks.json').read_text(encoding='utf-8'))
    metadata = json.loads((folder / 'metadata.json').read_text(encoding='utf-8'))
    if index.ntotal != len(chunks) or len(chunks) != len(metadata):
        raise ValueError('Handwritten note index metadata is inconsistent.')
    results = search_faiss(index, generate_query_embedding(question), chunks, top_k)
    for result in results:
        result['page'] = metadata[result['chunk_number'] - 1]['page']
    return results

