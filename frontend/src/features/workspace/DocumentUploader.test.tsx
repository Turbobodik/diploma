import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import { DocumentUploader } from './DocumentUploader';

describe('DocumentUploader', () => {
  it('enables multi-file selection and passes all valid files to onUpload', async () => {
    const onUpload = vi.fn().mockResolvedValue([]);
    const { container } = render(<DocumentUploader uploading={false} onUpload={onUpload} />);

    const input = container.querySelector('#document-file-input') as HTMLInputElement;
    expect(input).toBeInTheDocument();
    expect(input.multiple).toBe(true);

    const fileA = new File(['Scientific claim A.'], 'paper_a.txt', { type: 'text/plain' });
    const fileB = new File(['%PDF-1.4 content'], 'paper_b.pdf', { type: 'application/pdf' });

    fireEvent.change(input, { target: { files: [fileA, fileB] } });

    expect(onUpload).toHaveBeenCalledTimes(1);
    expect(onUpload).toHaveBeenCalledWith([fileA, fileB]);
  });

  it('uploads valid dropped files while reporting invalid files in the same batch', async () => {
    const onUpload = vi
      .fn()
      .mockResolvedValue([
        { filename: 'paper_a.txt', message: 'This file is already in the project' },
      ]);
    render(<DocumentUploader uploading={false} onUpload={onUpload} />);

    const dropzone = screen.getByRole('button', {
      name: /Upload scientific PDF or TXT documents/i,
    });
    const validFile = new File(['Valid paper text.'], 'paper_a.txt', { type: 'text/plain' });
    const badFile = new File(['PNGDATA'], 'diagram.png', { type: 'image/png' });
    const emptyFile = new File([], 'empty.pdf', { type: 'application/pdf' });

    fireEvent.drop(dropzone, {
      dataTransfer: { files: [validFile, badFile, emptyFile] },
    });

    expect(onUpload).toHaveBeenCalledTimes(1);
    expect(onUpload).toHaveBeenCalledWith([validFile]);

    expect(await screen.findByText(/3 files could not be uploaded/i)).toBeInTheDocument();
    expect(screen.getByText(/diagram\.png:/i)).toBeInTheDocument();
    expect(screen.getByText(/empty\.pdf:/i)).toBeInTheDocument();
    expect(screen.getByText(/This file is already in the project/i)).toBeInTheDocument();
  });

  it('shows batch upload progress indicator when uploading multiple files', () => {
    render(
      <DocumentUploader
        uploading
        uploadProgress={{
          total: 4,
          completed: 1,
          succeeded: 1,
          failed: 0,
          currentFileName: 'study_two.pdf',
        }}
        onUpload={vi.fn()}
      />,
    );

    const progress = screen.getByRole('status');
    expect(progress).toHaveTextContent(/Uploading 2 of 4: study_two\.pdf/i);
    expect(progress).toHaveTextContent('25%');
  });

  it('triggers the hidden file input click once without bubbling back to the dropzone', () => {
    const { container } = render(<DocumentUploader uploading={false} onUpload={vi.fn()} />);
    const input = container.querySelector('#document-file-input') as HTMLInputElement;
    const dropzone = screen.getByRole('button', {
      name: /Upload scientific PDF or TXT documents/i,
    });
    const chooseBtn = screen.getByRole('button', { name: /Choose files/i });

    expect(dropzone.contains(input)).toBe(false);

    const clickSpy = vi.spyOn(input, 'click');
    fireEvent.click(chooseBtn);
    expect(clickSpy).toHaveBeenCalledTimes(1);

    fireEvent.click(dropzone);
    expect(clickSpy).toHaveBeenCalledTimes(2);
    clickSpy.mockRestore();
  });

  it('accepts PDF/TXT files when browser reports octet-stream or x-pdf MIME types', () => {
    const onUpload = vi.fn().mockResolvedValue([]);
    const { container } = render(<DocumentUploader uploading={false} onUpload={onUpload} />);
    const input = container.querySelector('#document-file-input') as HTMLInputElement;

    const pdfAlt = new File(['%PDF-1.4'], 'paper_win.pdf', { type: 'application/x-pdf' });
    const txtOctet = new File(['Some scientific text.'], 'paper_win.txt', {
      type: 'application/octet-stream',
    });

    fireEvent.change(input, { target: { files: [pdfAlt, txtOctet] } });
    expect(onUpload).toHaveBeenCalledWith([pdfAlt, txtOctet]);
  });
});
