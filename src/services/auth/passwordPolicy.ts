export interface PasswordPolicyConstraints {
  minLength: number;
  maxLength: number;
}

export interface PasswordStrengthAssessment {
  length: number;
  meetsLength: boolean;
  withinMaxLength: boolean;
  hasNonWhitespace: boolean;
  notTrivialRepeat: boolean;
  isValidForSubmission: boolean;
  score: 0 | 1 | 2 | 3 | 4;
  label: 'Too short' | 'Needs variety' | 'Fair' | 'Strong' | 'Very strong';
  guidance: string[];
}

export const DEFAULT_PASSWORD_POLICY: PasswordPolicyConstraints = {
  minLength: 15,
  maxLength: 512,
};

export function assessPasswordStrength(
  rawPassword: string,
  policy: PasswordPolicyConstraints = DEFAULT_PASSWORD_POLICY,
): PasswordStrengthAssessment {
  const normalized = typeof rawPassword === 'string' ? rawPassword.normalize('NFKC') : '';
  const length = normalized.length;
  const trimmed = normalized.trim();
  const hasNonWhitespace = trimmed.length > 0;
  const meetsLength = length >= policy.minLength;
  const withinMaxLength = length <= policy.maxLength;
  const uniqueChars = new Set(normalized).size;
  const notTrivialRepeat = trimmed.length === 0 ? false : uniqueChars >= 4;

  const hasLower = /[a-z]/.test(normalized);
  const hasUpper = /[A-Z]/.test(normalized);
  const hasDigit = /\d/.test(normalized);
  const hasSymbolOrSpace = /[^A-Za-z0-9]/.test(normalized);
  const classCount = [hasLower, hasUpper, hasDigit, hasSymbolOrSpace].filter(Boolean).length;

  const guidance: string[] = [];
  if (!meetsLength) {
    guidance.push(`Use at least ${policy.minLength} characters (passphrases with spaces are supported).`);
  }
  if (!withinMaxLength) {
    guidance.push(`Keep your password under ${policy.maxLength} characters.`);
  }
  if (length > 0 && !hasNonWhitespace) {
    guidance.push('Password cannot consist solely of whitespace.');
  } else if (meetsLength && !notTrivialRepeat) {
    guidance.push('Avoid repeating a small set of identical characters.');
  }

  let score: 0 | 1 | 2 | 3 | 4 = 0;
  let label: PasswordStrengthAssessment['label'] = 'Too short';

  if (!meetsLength || !hasNonWhitespace || !withinMaxLength) {
    score = length === 0 ? 0 : 1;
    label = 'Too short';
  } else if (!notTrivialRepeat) {
    score = 1;
    label = 'Needs variety';
  } else if (length >= 26 && classCount >= 2) {
    score = 4;
    label = 'Very strong';
  } else if (length >= 20 || (length >= policy.minLength && classCount >= 3)) {
    score = 3;
    label = 'Strong';
  } else {
    score = 2;
    label = 'Fair';
  }

  const isValidForSubmission = meetsLength && withinMaxLength && hasNonWhitespace && notTrivialRepeat;

  return {
    length,
    meetsLength,
    withinMaxLength,
    hasNonWhitespace,
    notTrivialRepeat,
    isValidForSubmission,
    score,
    label,
    guidance,
  };
}
