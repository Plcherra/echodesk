export const PASSWORD_RULES: { label: string; test: (value: string) => boolean }[] = [
  { label: "At least 8 characters", test: (value) => value.length >= 8 },
  { label: "One uppercase letter", test: (value) => /[A-Z]/.test(value) },
  { label: "One lowercase letter", test: (value) => /[a-z]/.test(value) },
  { label: "One number", test: (value) => /\d/.test(value) },
  { label: "One symbol (like ! @ # %)", test: (value) => /[^A-Za-z0-9]/.test(value) },
];

export function passwordError(value: string): string | null {
  const missing = PASSWORD_RULES.find((rule) => !rule.test(value));
  return missing ? `Password needs: ${missing.label.toLowerCase()}.` : null;
}
