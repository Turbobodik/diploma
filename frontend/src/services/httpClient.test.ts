import { AxiosError, type AxiosAdapter, type AxiosResponse } from 'axios';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { createHttpClient, normalizeAxiosError, registerHttpHandlers } from './httpClient';

function makeAxiosError(status: number, data: unknown, headers: Record<string, string> = {}) {
  const response = {
    status,
    statusText: 'Error',
    headers,
    config: { headers: {} },
    data,
  } as unknown as AxiosResponse;
  return new AxiosError('Request failed', 'ERR_BAD_RESPONSE', undefined, undefined, response);
}

afterEach(() => {
  registerHttpHandlers({});
});

describe('normalizeAxiosError', () => {
  it('extracts structured backend ErrorOut payloads and request_id', () => {
    const err = makeAxiosError(404, {
      code: 'not_found',
      message: 'Project not found',
      request_id: 'req-abc-123',
    });
    expect(normalizeAxiosError(err)).toEqual({
      status: 404,
      code: 'not_found',
      message: 'Project not found',
      requestId: 'req-abc-123',
    });
  });

  it('maps standard HTTP 401/403/429/500/504 statuses to user-friendly fallback messages', () => {
    expect(normalizeAxiosError(makeAxiosError(401, null)).code).toBe('unauthorized');
    expect(normalizeAxiosError(makeAxiosError(403, null)).code).toBe('forbidden');
    expect(normalizeAxiosError(makeAxiosError(429, null)).code).toBe('rate_limited');
    expect(normalizeAxiosError(makeAxiosError(500, null)).code).toBe('internal_error');
    expect(normalizeAxiosError(makeAxiosError(504, null)).code).toBe('gateway_timeout');
  });

  it('handles network failures without an HTTP response', () => {
    const networkErr = new AxiosError('Network Error', 'ERR_NETWORK');
    const normalized = normalizeAxiosError(networkErr);
    expect(normalized.status).toBe(0);
    expect(normalized.code).toBe('network_error');
  });

  it('distinguishes request timeouts from backend-unreachable network errors', () => {
    const timeoutErr = new AxiosError('timeout of 60000ms exceeded', 'ECONNABORTED');
    const normalized = normalizeAxiosError(timeoutErr);
    expect(normalized.status).toBe(0);
    expect(normalized.code).toBe('timeout_error');
    expect(normalized.message).toMatch(/timed out/i);
  });
});

describe('createHttpClient resilience', () => {
  it('retries transient GET network failures and recovers without triggering global error', async () => {
    const onGlobalError = vi.fn();
    const onRequestSuccess = vi.fn();
    registerHttpHandlers({ onGlobalError, onRequestSuccess });

    let calls = 0;
    const adapter: AxiosAdapter = async (config) => {
      calls += 1;
      if (calls === 1) {
        throw new AxiosError('Network Error', 'ERR_NETWORK', config);
      }
      return {
        data: { status: 'ok' },
        status: 200,
        statusText: 'OK',
        headers: {},
        config,
      };
    };

    const client = createHttpClient('https://api.example.test', {
      maxGetRetries: 2,
      retryBaseDelayMs: 0,
    });
    const res = await client.get('/api/v1/projects', { adapter });

    expect(calls).toBe(2);
    expect(res.data).toEqual({ status: 'ok' });
    expect(onGlobalError).not.toHaveBeenCalled();
    expect(onRequestSuccess).toHaveBeenCalledWith('/api/v1/projects');
  });

  it('does not retry non-idempotent POST requests and suppresses global error when silent', async () => {
    const onGlobalError = vi.fn();
    registerHttpHandlers({ onGlobalError });

    let postCalls = 0;
    const postAdapter: AxiosAdapter = async (config) => {
      postCalls += 1;
      throw new AxiosError('Network Error', 'ERR_NETWORK', config);
    };

    const client = createHttpClient('https://api.example.test', {
      maxGetRetries: 2,
      retryBaseDelayMs: 0,
    });

    await expect(
      client.post('/api/v1/projects', { name: 'A' }, { adapter: postAdapter }),
    ).rejects.toThrow();
    expect(postCalls).toBe(1);
    expect(onGlobalError).toHaveBeenCalledTimes(1);

    onGlobalError.mockClear();
    await expect(
      client.get('/health', { adapter: postAdapter, silent: true, maxRetries: 0 }),
    ).rejects.toThrow();
    expect(onGlobalError).not.toHaveBeenCalled();
  });
});
