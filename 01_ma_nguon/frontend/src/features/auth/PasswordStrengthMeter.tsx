import React from "react";
import { Check, X } from "lucide-react";

export interface PasswordValidationContext {
  username?: string;
  email?: string;
}

export interface PasswordRuleResult {
  id: string;
  label: string;
  passed: boolean;
}

export function evaluatePasswordRules(
  password: string,
  context?: PasswordValidationContext
): PasswordRuleResult[] {
  const lower = password.toLowerCase();
  const uname = context?.username?.trim().toLowerCase() ?? "";
  const emailLocal = context?.email?.split("@")[0]?.trim().toLowerCase() ?? "";

  const containsIdentity =
    (uname.length >= 3 && lower.includes(uname)) ||
    (emailLocal.length >= 3 && lower.includes(emailLocal));

  return [
    {
      id: "length",
      label: "Độ dài từ 8 đến 128 ký tự",
      passed: password.length >= 8 && password.length <= 128,
    },
    {
      id: "upper",
      label: "Có ít nhất 1 chữ hoa (A–Z)",
      passed: /[A-Z]/.test(password),
    },
    {
      id: "lower",
      label: "Có ít nhất 1 chữ thường (a–z)",
      passed: /[a-z]/.test(password),
    },
    {
      id: "digit",
      label: "Có ít nhất 1 chữ số (0–9)",
      passed: /[0-9]/.test(password),
    },
    {
      id: "special",
      label: "Có ít nhất 1 ký tự đặc biệt (!@#$...)",
      passed: /[^A-Za-z0-9\s]/.test(password),
    },
    {
      id: "no-control",
      label: "Không chứa ký tự điều khiển",
      passed: password.length > 0 && !/[\x00-\x1f\x7f]/.test(password),
    },
    ...(uname.length >= 3 || emailLocal.length >= 3
      ? [
          {
            id: "no-identity",
            label: "Không chứa tên đăng nhập hoặc email",
            passed: password.length > 0 && !containsIdentity,
          },
        ]
      : []),
  ];
}

export function validatePasswordPolicy(
  password: string,
  context?: PasswordValidationContext
): { valid: boolean; errors: string[] } {
  const rules = evaluatePasswordRules(password, context);
  const failed = rules.filter((r) => !r.passed).map((r) => r.label);
  return { valid: failed.length === 0, errors: failed };
}

export const PasswordStrengthMeter: React.FC<{
  password: string;
  username?: string;
  email?: string;
}> = ({ password, username, email }) => {
  const rules = evaluatePasswordRules(password, { username, email });
  const coreRules = rules.filter((r) => r.id !== "no-control");
  const passedCount = coreRules.filter((r) => r.passed).length;
  const totalCount = coreRules.length;
  const pct = password ? Math.round((passedCount / totalCount) * 100) : 0;

  let label = "Chưa nhập";
  let barClass = "bg-slate-200 dark:bg-slate-700";
  let textClass = "text-slate-500 dark:text-slate-400";

  if (password.length > 0) {
    if (pct < 50) {
      label = "Yếu";
      barClass = "bg-red-500";
      textClass = "text-red-600 dark:text-red-400";
    } else if (pct < 80) {
      label = "Trung bình";
      barClass = "bg-amber-500";
      textClass = "text-amber-600 dark:text-amber-400";
    } else if (pct < 100) {
      label = "Khá mạnh";
      barClass = "bg-blue-500";
      textClass = "text-blue-600 dark:text-blue-400";
    } else {
      label = "Rất mạnh";
      barClass = "bg-emerald-500";
      textClass = "text-emerald-600 dark:text-emerald-400";
    }
  }

  return (
    <div className="space-y-2 rounded-lg border border-slate-200/80 bg-slate-50/70 p-3 dark:border-slate-800 dark:bg-slate-900/50">
      <div className="flex items-center justify-between text-xs">
        <span className="font-medium text-slate-600 dark:text-slate-300">Độ mạnh mật khẩu</span>
        <span className={`font-semibold ${textClass}`}>{label}</span>
      </div>
      <div
        role="progressbar"
        aria-label="Độ mạnh mật khẩu"
        aria-valuemin={0}
        aria-valuemax={100}
        aria-valuenow={pct}
        className="h-1.5 w-full overflow-hidden rounded-full bg-slate-200 dark:bg-slate-800"
      >
        <div
          className={`h-full rounded-full transition-all duration-300 ${barClass}`}
          style={{ width: `${pct}%` }}
        />
      </div>
      <ul className="grid grid-cols-1 gap-1 pt-1 sm:grid-cols-2">
        {rules
          .filter((r) => r.id !== "no-control")
          .map((r) => (
            <li
              key={r.id}
              className={`flex items-center gap-1.5 text-[11px] ${
                r.passed
                  ? "text-emerald-700 dark:text-emerald-400"
                  : "text-slate-500 dark:text-slate-400"
              }`}
            >
              {r.passed ? (
                <Check className="h-3 w-3 shrink-0 text-emerald-600 dark:text-emerald-400" />
              ) : (
                <X className="h-3 w-3 shrink-0 text-slate-400" />
              )}
              <span>{r.label}</span>
            </li>
          ))}
      </ul>
    </div>
  );
};
