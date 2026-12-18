import { useCallback, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { checkTestPatterns, describeApiError, type ShowConfigData, type TestPatternCheckResult, type TestPatternSettings } from '../../lib/api';

export const TEST_PATTERN_CHECK_DELAY_MS = 200;

export type TestPatternCheckState = {
  result: TestPatternCheckResult | null;
  checking: boolean;
  error: string | null;
  checkNow: () => Promise<TestPatternCheckResult | null>;
};

export function useTestPatternCheck(
  showName: string,
  screens: ShowConfigData['screens'],
  testPatterns: TestPatternSettings | undefined,
  enabled = true
): TestPatternCheckState {
  const [result, setResult] = useState<TestPatternCheckResult | null>(null);
  const [checking, setChecking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const sequenceRef = useRef(0);
  const latestRef = useRef({ showName, screens, testPatterns });
  const hasRunRef = useRef(false);
  const timeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useLayoutEffect(() => {
    latestRef.current = { showName, screens, testPatterns };
  }, [showName, screens, testPatterns]);

  const key = enabled ? JSON.stringify([showName, screens, testPatterns ?? null]) : null;

  const run = useCallback(async () => {
    const mine = ++sequenceRef.current;
    const current = latestRef.current;

    if (!enabled) return null;

    setChecking(true);
    setError(null);

    try {
      const res = await checkTestPatterns({
        show_name: current.showName,
        screens: current.screens,
        test_patterns: current.testPatterns ?? undefined,
      });

      if (mine === sequenceRef.current) {
        setResult(res);
        setError(null);
        setChecking(false);
      }

      return res;
    } catch (err) {
      if (mine === sequenceRef.current) {
        setError(`Couldn't check test patterns: ${describeApiError(err)}`);
        setChecking(false);
      }
      return null;
    }
  }, [enabled]);

  useEffect(() => {
    const runWithDelay = () => {
      // Schedule with setTimeout to avoid direct setState in effect body
      timeoutRef.current = window.setTimeout(run, hasRunRef.current ? TEST_PATTERN_CHECK_DELAY_MS : 0);
    };

    if (key !== null) {
      hasRunRef.current = true;
      runWithDelay();
    }

    return () => {
      if (timeoutRef.current) {
        clearTimeout(timeoutRef.current);
        timeoutRef.current = null;
      }
    };
  }, [key, run]);

  const checkNow = useCallback(async (): Promise<TestPatternCheckResult | null> => {
    // Bypass debounce: run immediately
    const mine = ++sequenceRef.current;
    const current = latestRef.current;

    if (!enabled) return null;

    setChecking(true);
    setError(null);

    try {
      const res = await checkTestPatterns({
        show_name: current.showName,
        screens: current.screens,
        test_patterns: current.testPatterns ?? undefined,
      });

      if (mine === sequenceRef.current) {
        setResult(res);
        setError(null);
        setChecking(false);
      }

      return res;
    } catch (err) {
      if (mine === sequenceRef.current) {
        setError(`Couldn't check test patterns: ${describeApiError(err)}`);
        setChecking(false);
      }
      return null;
    }
  }, [enabled]);

  return { result, checking, error, checkNow };
}
