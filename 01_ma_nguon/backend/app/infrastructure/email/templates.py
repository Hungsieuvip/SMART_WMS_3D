"""SmartWMS 3D branded HTML & plain-text email templates."""

from __future__ import annotations

import html


def render_password_reset_email(
    *,
    full_name: str,
    username: str,
    reset_url: str,
    expire_minutes: int,
) -> tuple[str, str, str]:
    """Render SmartWMS 3D password recovery email (subject, html_body, text_body).

    Never includes plaintext passwords; delivers only the single-use reset link.
    """
    safe_name = html.escape(full_name)
    safe_username = html.escape(username)
    safe_url = html.escape(reset_url, quote=True)

    subject = "[SmartWMS 3D] Yêu cầu đặt lại mật khẩu tài khoản"
    text_body = (
        f"Xin chào {full_name} ({username}),\n\n"
        "Chúng tôi nhận được yêu cầu đặt lại mật khẩu cho tài khoản SmartWMS 3D của bạn.\n"
        f"Vui lòng mở liên kết dưới đây trong vòng {expire_minutes} phút để tạo mật khẩu mới:\n\n"
        f"{reset_url}\n\n"
        "Lưu ý bảo mật:\n"
        f"- Liên kết chỉ sử dụng được một lần và hết hạn sau {expire_minutes} phút.\n"
        "- Sau khi đặt lại mật khẩu thành công, toàn bộ phiên đăng nhập đang hoạt động sẽ bị thu hồi.\n"
        "- Nếu bạn không gửi yêu cầu này, hãy bỏ qua email này; mật khẩu hiện tại của bạn vẫn an toàn.\n\n"
        "Trân trọng,\nSmartWMS 3D Enterprise Security"
    )

    html_body = f"""<!DOCTYPE html>
<html lang="vi">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Đặt lại mật khẩu SmartWMS 3D</title>
</head>
<body style="margin:0;padding:0;background-color:#0f172a;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#0f172a;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="padding:32px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:580px;background-color:#ffffff;border-radius:12px;overflow:hidden;box-shadow:0 12px 32px rgba(15,23,42,0.28);">
          <tr>
            <td style="background:linear-gradient(135deg,#0f172a 0%,#1e3a8a 60%,#0284c7 100%);padding:26px 32px;color:#ffffff;">
              <div style="font-size:12px;letter-spacing:1.4px;text-transform:uppercase;color:#93c5fd;font-weight:700;">
                SmartWMS 3D · Enterprise Warehouse Security
              </div>
              <h1 style="margin:8px 0 0;font-size:22px;line-height:1.3;font-weight:700;color:#ffffff;">
                Khôi phục mật khẩu tài khoản
              </h1>
            </td>
          </tr>
          <tr>
            <td style="padding:28px 32px;font-size:15px;line-height:1.6;color:#334155;">
              <p style="margin:0 0 16px;">Xin chào <strong>{safe_name}</strong> (tài khoản: <code>{safe_username}</code>),</p>
              <p style="margin:0 0 20px;">
                Hệ thống SmartWMS 3D vừa nhận được yêu cầu đặt lại mật khẩu cho tài khoản của bạn.
                Nhấn nút bên dưới để thiết lập mật khẩu mới:
              </p>
              <table role="presentation" cellspacing="0" cellpadding="0" style="margin:24px 0;">
                <tr>
                  <td align="center" bgcolor="#1d4ed8" style="border-radius:8px;">
                    <a href="{safe_url}" target="_blank" rel="noopener noreferrer"
                       style="display:inline-block;padding:13px 26px;font-size:15px;font-weight:600;color:#ffffff;text-decoration:none;border-radius:8px;">
                      Đặt lại mật khẩu ngay
                    </a>
                  </td>
                </tr>
              </table>
              <p style="margin:0 0 12px;font-size:13px;color:#64748b;">
                Hoặc sao chép liên kết sau vào trình duyệt:
              </p>
              <p style="margin:0 0 20px;padding:12px;background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;word-break:break-all;font-size:12px;color:#0f172a;">
                {safe_url}
              </p>
              <div style="padding:14px 16px;background:#fff7ed;border-left:4px solid #f59e0b;border-radius:4px;font-size:13px;color:#78350f;">
                <strong>Lưu ý bảo mật:</strong>
                <ul style="margin:8px 0 0;padding-left:18px;">
                  <li>Liên kết này chỉ có hiệu lực <strong>1 lần</strong> và tự động hết hạn sau <strong>{expire_minutes} phút</strong>.</li>
                  <li>Toàn bộ phiên đăng nhập hiện có trên các thiết bị sẽ bị thu hồi sau khi đặt lại mật khẩu.</li>
                  <li>Nếu bạn không yêu cầu thao tác này, vui lòng bỏ qua email và liên hệ quản trị viên nếu nghi ngờ bất thường.</li>
                </ul>
              </div>
            </td>
          </tr>
          <tr>
            <td style="padding:18px 32px;background:#f8fafc;border-top:1px solid #e2e8f0;font-size:12px;color:#64748b;text-align:center;">
              SmartWMS 3D Digital Twin &amp; Enterprise Warehouse Management · Email bảo mật tự động
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>"""
    return subject, html_body, text_body
