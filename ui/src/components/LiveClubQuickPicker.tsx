import { useEffect, useRef, useState } from 'react';

type Choice = { id: string; club: string; labelOnly?: boolean };

export function LiveClubQuickPicker({
  choices,
  selected,
  disabled,
  onSelect,
  recognize,
  recognitionChoices = choices,
}: {
  choices: Choice[];
  selected?: string;
  disabled: boolean;
  onSelect: (id: string) => void;
  recognize?: (signal: AbortSignal) => Promise<number | null>;
  recognitionChoices?: Choice[];
}) {
  const request = useRef<AbortController | null>(null);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState('');
  useEffect(() => () => request.current?.abort(), []);

  function manual(id: string) {
    request.current?.abort();
    request.current = null;
    setPending(false);
    setNotice('');
    onSelect(id);
  }

  async function find() {
    if (!recognize || disabled || request.current || !recognitionChoices.length || recognitionChoices.length > 24)
      return;
    const controller = new AbortController();
    request.current = controller;
    setPending(true);
    setNotice('');
    try {
      const match = await recognize(controller.signal);
      if (controller.signal.aborted) return;
      if (match === null) {
        setNotice('No clear match. Your selected club was kept.');
      } else if (Number.isInteger(match) && match >= 0 && match < recognitionChoices.length) {
        const club = recognitionChoices[match];
        onSelect(club.id);
        setNotice(`Recognized ${club.club} for the next start.`);
      } else {
        setNotice('Club match unavailable. Your selected club was kept.');
      }
    } catch {
      if (!controller.signal.aborted) setNotice('Hold the club steady and try again. Your selected club was kept.');
    } finally {
      if (!controller.signal.aborted) {
        request.current = null;
        setPending(false);
      }
    }
  }

  return (
    <div className="live-stage__club-selection">
      <div className="live-stage__club-picker">
        <label>
          <span aria-hidden="true">Club</span>{' '}
          <select
            aria-label="Quick club selection"
            value={choices.find((choice) => choice.id === selected)?.id ?? ''}
            disabled={disabled || choices.length === 0}
            onChange={(event) => manual(event.target.value)}
          >
            <option value="">{choices.length ? 'Select club' : 'No clubs in this player’s bag'}</option>
            {choices.map((choice) => (
              <option key={choice.id} value={choice.id}>
                {choice.club}
                {choice.labelOnly ? ' · not calibrated for this camera' : ''}
              </option>
            ))}
          </select>
        </label>
        {recognize && recognitionChoices.length > 0 && recognitionChoices.length <= 24 && (
          <button
            type="button"
            disabled={disabled || pending}
            aria-label="Recognize training club from camera"
            onClick={() => void find()}
          >
            {pending ? 'Looking…' : 'Find club'}
          </button>
        )}
      </div>
      {notice && (
        <span className="live-stage__club-match" aria-label="Club recognition result" aria-live="polite">
          {notice}
        </span>
      )}
    </div>
  );
}
