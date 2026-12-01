import { configureStore } from '@reduxjs/toolkit';
import { afterEach, describe, expect, it, vi } from 'vitest';

import type { DocumentItem } from '../models/api';
import { workspaceService } from '../services/workspaceService';
import uiReducer from './uiSlice';
import workspaceReducer, { uploadDocumentsThunk } from './workspaceSlice';

function createTestStore() {
  return configureStore({
    reducer: {
      ui: uiReducer,
      workspace: workspaceReducer,
    },
  });
}

function makeDoc(id: string, name: string): DocumentItem {
  return {
    id,
    original_name: name,
    media_type: 'text/plain',
    size_bytes: 120,
    status: 'ready',
    error_message: null,
    page_count: null,
    created_at: '2026-12-01T10:00:00+00:00',
  };
}

describe('uploadDocumentsThunk', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('uploads multiple files sequentially, prepends each document, and pushes one summary toast', async () => {
    const store = createTestStore();
    const uploadSpy = vi
      .spyOn(workspaceService, 'uploadDocument')
      .mockResolvedValueOnce(makeDoc('d-1', 'paper_1.txt'))
      .mockResolvedValueOnce(makeDoc('d-2', 'paper_2.txt'));

    const files = [
      new File(['Paper one content.'], 'paper_1.txt', { type: 'text/plain' }),
      new File(['Paper two content.'], 'paper_2.txt', { type: 'text/plain' }),
    ];

    const result = await store.dispatch(uploadDocumentsThunk({ projectId: 'proj-1', files }));
    expect(uploadDocumentsThunk.fulfilled.match(result)).toBe(true);
    expect(uploadSpy).toHaveBeenCalledTimes(2);

    const state = store.getState();
    expect(state.workspace.uploading).toBe(false);
    expect(state.workspace.uploadProgress).toBeNull();
    expect(state.workspace.documents.map((d) => d.id)).toEqual(['d-2', 'd-1']);
    expect(state.ui.toasts).toHaveLength(1);
    expect(state.ui.toasts[0].variant).toBe('success');
    expect(state.ui.toasts[0].title).toBe('2 documents uploaded');
  });

  it('handles partial failures without aborting remaining files and emits warning toast', async () => {
    const store = createTestStore();
    vi.spyOn(workspaceService, 'uploadDocument')
      .mockResolvedValueOnce(makeDoc('d-1', 'paper_1.txt'))
      .mockRejectedValueOnce(new Error('This file is already in the project'))
      .mockResolvedValueOnce(makeDoc('d-3', 'paper_3.txt'));

    const files = [
      new File(['One'], 'paper_1.txt', { type: 'text/plain' }),
      new File(['Dup'], 'paper_dup.txt', { type: 'text/plain' }),
      new File(['Three'], 'paper_3.txt', { type: 'text/plain' }),
    ];

    const result = await store.dispatch(uploadDocumentsThunk({ projectId: 'proj-1', files }));
    expect(uploadDocumentsThunk.fulfilled.match(result)).toBe(true);
    if (uploadDocumentsThunk.fulfilled.match(result)) {
      expect(result.payload.uploaded).toHaveLength(2);
      expect(result.payload.failed).toEqual([
        { filename: 'paper_dup.txt', message: 'This file is already in the project' },
      ]);
    }

    const state = store.getState();
    expect(state.workspace.documents.map((d) => d.id)).toEqual(['d-3', 'd-1']);
    expect(state.ui.toasts).toHaveLength(1);
    expect(state.ui.toasts[0].variant).toBe('warning');
    expect(state.ui.toasts[0].title).toBe('2 of 3 documents uploaded');
  });
});
