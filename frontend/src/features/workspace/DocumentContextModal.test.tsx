import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { workspaceService } from '../../services/workspaceService';
import { DocumentContextModal } from './DocumentContextModal';

describe('DocumentContextModal', () => {
  const originalCreateObjectURL = URL.createObjectURL;
  const originalRevokeObjectURL = URL.revokeObjectURL;

  beforeEach(() => {
    URL.createObjectURL = vi.fn(() => 'blob:https://factmap.local/test-pdf');
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(workspaceService, 'getDocumentContext').mockResolvedValue({
      document_id: 'doc-1',
      document_name: 'study.pdf',
      page_no: 5,
      total_chars: 1000,
      window_start: 0,
      window_end: 80,
      highlight_start: 10,
      highlight_end: 30,
      excerpt: 'Some intro text about cognitive skills and memory in scientific papers.',
      has_before: false,
      has_after: true,
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    URL.createObjectURL = originalCreateObjectURL;
    URL.revokeObjectURL = originalRevokeObjectURL;
  });

  it('opens Original PDF iframe on the exact #page=N without hanging on skeleton', async () => {
    vi.spyOn(workspaceService, 'getDocumentFileBlob').mockResolvedValue(
      new Blob(['%PDF-1.4 fake'], { type: 'application/pdf' }),
    );
    const user = userEvent.setup();

    render(
      <DocumentContextModal
        projectId="proj-1"
        target={{
          documentId: 'doc-1',
          documentName: 'study.pdf',
          charStart: 10,
          charEnd: 30,
          pageNo: 5,
        }}
        onClose={vi.fn()}
      />,
    );

    await user.click(screen.getByRole('tab', { name: /Original PDF/i }));

    await waitFor(() => {
      const iframe = screen.getByTitle('Original PDF — study.pdf');
      expect(iframe.getAttribute('src')).toBe('blob:https://factmap.local/test-pdf#page=5');
    });
  });

  it('shows 1-click re-attach button when an older upload returns 404', async () => {
    vi.spyOn(workspaceService, 'getDocumentFileBlob').mockRejectedValue({
      isAxiosError: true,
      response: {
        status: 404,
        data: new Blob([JSON.stringify({ message: 'Original file binary is unavailable' })], {
          type: 'application/json',
        }),
      },
      message: 'Request failed with status code 404',
    });
    const user = userEvent.setup();

    render(
      <DocumentContextModal
        projectId="proj-1"
        target={{
          documentId: 'doc-1',
          documentName: 'study.pdf',
          charStart: 10,
          charEnd: 30,
          pageNo: 5,
        }}
        onClose={vi.fn()}
      />,
    );

    await user.click(screen.getByRole('tab', { name: /Original PDF/i }));

    await waitFor(() => {
      expect(
        screen.getByRole('button', { name: /Attach original PDF \(no re-analysis\)/i }),
      ).toBeInTheDocument();
    });
  });
});
