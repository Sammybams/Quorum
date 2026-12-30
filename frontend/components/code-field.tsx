/** Where people type the 6-digit code from their authenticator app, or a recovery code. */
export default function CodeField({
  value,
  onChange,
  recovery = false,
  autoFocus = false,
  hint,
}: {
  value: string;
  onChange: (value: string) => void;
  recovery?: boolean;
  autoFocus?: boolean;
  hint?: string;
}) {
  return (
    <label>
      {recovery ? "Recovery code" : "6-digit code"}
      <input
        key={recovery ? "recovery" : "app"}
        className="code-input"
        type="text"
        inputMode={recovery ? "text" : "numeric"}
        autoComplete={recovery ? "off" : "one-time-code"}
        autoCapitalize={recovery ? "characters" : "off"}
        spellCheck={false}
        placeholder={recovery ? "XXXX-XXXX-XXXX-XXXX" : "123456"}
        maxLength={recovery ? 30 : 10}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        autoFocus={autoFocus}
        required
      />
      <span className="field-hint">
        {hint || (recovery ? "One of the codes you saved when you turned on two-step sign-in. Each works once." : "Open your authenticator app and enter the code for Quorum.")}
      </span>
    </label>
  );
}
