import type { WalkInPolicy } from "../lib/types";

type Props = {
  walkInPolicy: WalkInPolicy;
  walkInNote: string;
  serviceRequired: boolean;
  defaultAppointmentMinutes: number;
  disabled?: boolean;
  onWalkInPolicy: (value: WalkInPolicy) => void;
  onWalkInNote: (value: string) => void;
  onServiceRequired: (value: boolean) => void;
  onDefaultAppointmentMinutes: (value: number) => void;
};

export function BusinessBookingFields({
  walkInPolicy,
  walkInNote,
  serviceRequired,
  defaultAppointmentMinutes,
  disabled,
  onWalkInPolicy,
  onWalkInNote,
  onServiceRequired,
  onDefaultAppointmentMinutes,
}: Props) {
  return (
    <>
      <fieldset className="stack" disabled={disabled}>
        <legend>Do you accept walk-ins?</legend>
        <label className="choice">
          <input
            type="radio"
            name="walk-in-policy"
            checked={walkInPolicy === "yes"}
            onChange={() => onWalkInPolicy("yes")}
          />
          Yes
        </label>
        <label className="choice">
          <input
            type="radio"
            name="walk-in-policy"
            checked={walkInPolicy === "no"}
            onChange={() => onWalkInPolicy("no")}
          />
          No, appointment only
        </label>
        <label className="choice">
          <input
            type="radio"
            name="walk-in-policy"
            checked={walkInPolicy === "sometimes"}
            onChange={() => onWalkInPolicy("sometimes")}
          />
          Sometimes
        </label>
        {walkInPolicy === "sometimes" ? (
          <label className="field">
            <span>Walk-in note (optional)</span>
            <input value={walkInNote} onChange={(event) => onWalkInNote(event.target.value)} />
          </label>
        ) : null}
      </fieldset>
      <label className="field">
        <span>Default appointment length (minutes)</span>
        <input
          type="number"
          min={5}
          max={480}
          value={defaultAppointmentMinutes}
          onChange={(event) => onDefaultAppointmentMinutes(Number(event.target.value) || 30)}
        />
      </label>
      <label className="choice">
        <input
          type="checkbox"
          checked={serviceRequired}
          disabled={disabled}
          onChange={(event) => onServiceRequired(event.target.checked)}
        />
        Ask callers which service they need
      </label>
    </>
  );
}
