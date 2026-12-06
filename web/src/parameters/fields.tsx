import { useEffect, useState, type ReactNode } from "react";

interface NumberFieldProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step?: number;
  unit?: string;
  help?: string;
  testId?: string;
  disabled?: boolean;
  onCommit: (value: number) => void;
}

/** Valida contra el rango del esquema antes de enviar; el servidor vuelve a validar. */
export function NumberField({ label, value, min, max, step = 0.1, unit, help, testId, disabled, onCommit }: NumberFieldProps) {
  const [text, setText] = useState(String(value));
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    setText(String(value));
    setProblem(null);
  }, [value]);

  const commit = () => {
    const parsed = Number(text);
    if (text.trim() === "" || Number.isNaN(parsed)) return setProblem("Escribe un número.");
    if (parsed < min || parsed > max) return setProblem(`Rango permitido: ${min} a ${max}${unit ? ` ${unit}` : ""}.`);
    setProblem(null);
    if (parsed !== value) onCommit(parsed);
  };

  return (
    <label className="field">
      <span>
        {label}
        {unit && <em> ({unit})</em>}
      </span>
      <input
        type="number"
        data-testid={testId}
        value={text}
        min={min}
        max={max}
        step={step}
        disabled={disabled}
        onChange={(e) => setText(e.target.value)}
        onBlur={commit}
        onKeyDown={(e) => e.key === "Enter" && commit()}
      />
      {help && <small className="muted">{help}</small>}
      {problem && <small className="error-text">{problem}</small>}
    </label>
  );
}

interface SelectFieldProps<T extends string> {
  label: string;
  value: T;
  options: { value: T; label: string }[];
  testId?: string;
  onCommit: (value: T) => void;
}

export function SelectField<T extends string>({ label, value, options, testId, onCommit }: SelectFieldProps<T>) {
  return (
    <label className="field">
      <span>{label}</span>
      <select data-testid={testId} value={value} onChange={(e) => onCommit(e.target.value as T)}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </label>
  );
}

export function Group({ title, children }: { title: string; children: ReactNode }) {
  return (
    <fieldset className="group">
      <legend>{title}</legend>
      {children}
    </fieldset>
  );
}
