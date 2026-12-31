<div align="center">

# 8 VPN for Windows and Linux

**A desktop VPN / proxy client with Aether, Psiphon, Tor, Firefox VPN, WARP, OpenRung, Lantern and V2Ray**

English · [فارسی](#-فارسی)

[Releases](https://github.com/clubapp8/8vpn/releases) · [Android version](https://github.com/clubapp8/8vpn) · [Telegram](https://t.me/Clubapp8)

</div>

---

## English

<p align="center">
  <img src="screenshots/home.png" width="260" alt="Home">
  <img src="screenshots/settings.png" width="260" alt="Settings">
  <img src="screenshots/about.png" width="260" alt="About">
</p>

### About
8 VPN is the Windows and Linux version of the [8 VPN Android app](https://github.com/clubapp8/8vpn): one connect button, live statistics and several independent cores.

### Download
Builds are in **[Releases](https://github.com/clubapp8/8vpn/releases)**.
- **Windows:** `8VPN-Setup.exe` (installer), `8VPN-Portable.exe` or `8VPN-Windows-x64.zip`.
- **Linux (x86-64):** `8vpn_<version>_amd64.deb`, or `8VPN-Linux-x64.tar.gz` (extract and run `./8VPN`, or `./install.sh`).

### Features
- **Two modes:** VPN (all traffic, needs administrator rights) or Proxy only (sets the system proxy).
- **Aether** with WireGuard, MASQUE (HTTP/3 or HTTP/2), Gool, Gool classic and MASQUE-in-MASQUE. Core 2.5.0 (default on new installs) or 2.8.8.
  - Chains: Aether → Psiphon, Tor, Firefox or OpenRung; Psiphon → Aether; Tor → Aether; Psiphon or Tor alone.
  - **Handshake helper** (2.5.0; MASQUE, Gool, MASQUE-in-MASQUE): Psiphon, OpenRung, Lantern, Tor, Firefox or V2Ray helps Aether connect.
  - **Exit-country filter** on Aether → Psiphon / Tor.
- **WARP** (MASQUE): through Aether 2.5.0 or the standalone warpcore. TCP only.
- **OpenRung:** automatic, or a country or relay of your choice.
- **Lantern:** locations, smart routing, ad blocking, account sign-in, data bar, alert and optional automatic switching.
- **V2Ray:** your own proxies and subscriptions, automatic or manual choice, delay test, QR code from a picture.
- **Firefox VPN:** your own Firefox account, several accounts, usage chart and low-data alert.
- **Backup:** settings, Firefox accounts and V2Ray proxies in one password-locked file (`.8vbk`) that the Android app also opens. The split tunnel app list, the WARP device and Lantern accounts are not included.
- **Sharing:** one address for SOCKS5 and HTTP, switched from the button at the top without reconnecting. OpenRung, Lantern and V2Ray listen on this computer only, so use this to share them.
- Split tunnel, routing rules, custom DNS, reconnect, reset buttons, Persian and English, dark and light.

> WARP, OpenRung, Lantern and V2Ray are new on the desktop. Please report problems with the logs.

### How it works
```
VPN mode   : apps → TUN adapter (sing-box; Wintun on Windows) → local proxy of the active core → Internet
Proxy mode : system proxy → local proxy of the active core → Internet
```

### Components
| Component | Role | License |
|---|---|---|
| [Aether 2.5.0 / 2.8.8](https://github.com/CluvexStudio/Aether) | Main core; 2.8.8 from [clubapp8/8_Aether](https://github.com/clubapp8/8_Aether) | AGPL-3.0 |
| [sing-box 1.13.21](https://github.com/SagerNet/sing-box) | TUN device; runs the V2Ray proxies | GPL-3.0 |
| [Wintun 0.14.1](https://www.wintun.net) | Windows network adapter | - |
| [Psiphon tunnel core](https://github.com/Psiphon-Labs/psiphon-tunnel-core) | Psiphon routes | GPL-3.0 |
| [Tor + Lyrebird](https://gitlab.torproject.org/tpo/anti-censorship/pluggable-transports/lyrebird) | Tor routes and bridges | BSD-3-Clause |
| [ClubWizard](https://github.com/clubapp8/ClubWizard) | Firefox VPN (based on arman-vpn-client by armanlife) | GPL-3.0 |
| [warpcore + quic-go](https://github.com/quic-go/quic-go) | WARP over MASQUE | MIT (quic-go) |
| [radiance (lancore)](https://github.com/getlantern/radiance) | Lantern | GPL-3.0 |
| [connectcore (orcore)](https://github.com/openrung/openrung) | OpenRung | MPL-2.0 |
| [zxing-cpp](https://github.com/zxing-cpp/zxing-cpp) | QR codes from pictures | Apache-2.0 |
| [PyQt6](https://www.riverbankcomputing.com/software/pyqt/) | Interface | GPL-3.0 |

### Requirements
- Windows 64-bit; administrator permission for VPN mode.
- Linux 64-bit, glibc 2.35 or newer, X11 or Wayland. Libraries: `libxcb-cursor0`, `libxkbcommon-x11-0`, `libegl1`, `libgl1`.

### Linux notes
- **VPN mode:** the `.deb` and `install.sh` give `sing-box` the TUN capability once. The tar.gz run in place asks through `pkexec` (needs `libcap2-bin` and polkit).
- **Proxy mode:** sets the GNOME or KDE proxy and restores it on disconnect. Other programs can use `127.0.0.1:1822` (HTTP) or `127.0.0.1:1819` (SOCKS5); OpenRung, Lantern and V2Ray serve both on the SOCKS port.
- Settings and logs: `~/.config/8VPN`. Tray icon on GNOME needs the AppIndicator extension.
- Build: `../.github/workflows/linux.yml`.

### License and credits
8 VPN is released under the **GNU AGPL-3.0** ([LICENSE](LICENSE)). Thank you to the authors of the projects above; check each repository for its exact license.
- Firefox VPN here is an **unofficial** client. Firefox and Mozilla are trademarks of Mozilla.
- OpenRung and Lantern are third-party networks; their projects do not make or endorse 8 VPN.
- Telegram: [@Clubapp8](https://t.me/Clubapp8)

---

<div dir="rtl" align="right">

## 🇮🇷 فارسی

<p align="center">
  <img src="screenshots/home.png" width="260" alt="Home">
  <img src="screenshots/settings.png" width="260" alt="Settings">
  <img src="screenshots/about.png" width="260" alt="About">
</p>

### درباره‌ی برنامه
۸ وی‌پی‌ان نسخه‌ی ویندوز و لینوکس [برنامه‌ی اندروید 8 VPN](https://github.com/clubapp8/8vpn) است: یک دکمه‌ی اتصال، آمار زنده و چند هسته‌ی مستقل.

### دانلود
نسخه‌ها در **[Releases](https://github.com/clubapp8/8vpn/releases)** هستند.
- **ویندوز:** `8VPN-Setup.exe` (نصب‌کننده)، `8VPN-Portable.exe` یا `8VPN-Windows-x64.zip`.
- **لینوکس (x86-64):** `8vpn_<version>_amd64.deb` یا `8VPN-Linux-x64.tar.gz` (باز کنید و `./8VPN` یا `./install.sh` را اجرا کنید).

### امکانات
- **دو حالت:** VPN (کل ترافیک، نیاز به دسترسی ادمین) یا فقط پروکسی (پروکسی سیستم را تنظیم می‌کند).
- **Aether** با WireGuard، MASQUE (‏HTTP/3 یا HTTP/2)، Gool، Gool classic و MASQUE-in-MASQUE. هسته‌ی 2.5.0 (پیش‌فرض نصب تازه) یا 2.8.8.
  - زنجیره‌ها: Aether ← Psiphon، ‏Tor، ‏Firefox یا OpenRung؛ Psiphon ← Aether؛ Tor ← Aether؛ Psiphon یا Tor به‌تنهایی.
  - **کمک هندشیک** (2.5.0؛ با MASQUE، Gool، MASQUE-in-MASQUE): یکی از Psiphon، ‏OpenRung، ‏Lantern، ‏Tor، ‏Firefox یا V2Ray به اتصال Aether کمک می‌کند.
  - **فیلتر کشور خروجی** در Aether ← Psiphon / Tor.
- **WARP** (‏MASQUE): با Aether 2.5.0 یا هسته‌ی مستقل warpcore. فقط TCP.
- **OpenRung:** خودکار، یا کشور و رله‌ی دلخواه.
- **Lantern:** انتخاب لوکیشن، مسیریابی هوشمند، مسدود کردن تبلیغات، ورود با حساب، نوار حجم، هشدار و جابه‌جایی خودکار اختیاری.
- **V2Ray:** پروکسی‌ها و سابسکریپشن‌های خودتان، انتخاب خودکار یا دستی، تست پینگ، QR از عکس.
- **Firefox VPN:** با اکانت Firefox خودتان، چند اکانت، نمودار مصرف و هشدار کم‌حجم.
- **پشتیبان‌گیری:** تنظیمات، اکانت‌های Firefox و پروکسی‌های V2Ray در یک فایل رمزدار (`.8vbk`) که برنامه‌ی اندروید هم بازش می‌کند. فهرست تونل تفکیکی، دستگاه WARP و حساب‌های Lantern در آن نیستند.
- **اشتراک:** یک آدرس برای SOCKS5 و HTTP، با دکمه‌ی بالای برنامه و بدون قطع اتصال. OpenRung، ‏Lantern و V2Ray فقط روی همین رایانه گوش می‌دهند؛ برای اشتراکشان از همین استفاده کنید.
- تونل تفکیکی، قوانین مسیریابی، DNS دلخواه، اتصال مجدد، دکمه‌های بازنشانی، فارسی و انگلیسی، تم تیره و روشن.

> WARP، ‏OpenRung، ‏Lantern و V2Ray در نسخه‌ی دسکتاپ جدید هستند. مشکل‌ها را همراه لاگ گزارش کنید.

### اجزای استفاده‌شده
| جزء | نقش | مجوز |
|---|---|---|
| [Aether 2.5.0 / 2.8.8](https://github.com/CluvexStudio/Aether) | هسته‌ی اصلی؛ نسخه‌ی 2.8.8 از [clubapp8/8_Aether](https://github.com/clubapp8/8_Aether) | AGPL-3.0 |
| [sing-box 1.13.21](https://github.com/SagerNet/sing-box) | ساخت TUN؛ اجرای پروکسی‌های V2Ray | GPL-3.0 |
| [Wintun 0.14.1](https://www.wintun.net) | کارت شبکه‌ی مجازی ویندوز | - |
| [Psiphon tunnel core](https://github.com/Psiphon-Labs/psiphon-tunnel-core) | مسیرهای Psiphon | GPL-3.0 |
| [Tor + Lyrebird](https://gitlab.torproject.org/tpo/anti-censorship/pluggable-transports/lyrebird) | مسیرهای Tor و پل‌ها | BSD-3-Clause |
| [ClubWizard](https://github.com/clubapp8/ClubWizard) | Firefox VPN (بر پایه‌ی arman-vpn-client از armanlife) | GPL-3.0 |
| [warpcore + quic-go](https://github.com/quic-go/quic-go) | WARP روی MASQUE | MIT (quic-go) |
| [radiance (lancore)](https://github.com/getlantern/radiance) | Lantern | GPL-3.0 |
| [connectcore (orcore)](https://github.com/openrung/openrung) | OpenRung | MPL-2.0 |
| [zxing-cpp](https://github.com/zxing-cpp/zxing-cpp) | خواندن QR از عکس | Apache-2.0 |
| [PyQt6](https://www.riverbankcomputing.com/software/pyqt/) | رابط کاربری | GPL-3.0 |

### پیش‌نیازها
- ویندوز ۶۴ بیتی؛ دسترسی ادمین برای حالت VPN.
- لینوکس ۶۴ بیتی با glibc نسخه‌ی 2.35 یا بالاتر، X11 یا Wayland. کتابخانه‌ها: `libxcb-cursor0`، `libxkbcommon-x11-0`، `libegl1`، `libgl1`.

### نکته‌های لینوکس
- **حالت VPN:** بسته‌ی `.deb` و `install.sh` یک بار مجوز TUN را به `sing-box` می‌دهند. نسخه‌ی tar.gz بدون نصب، از `pkexec` رمز می‌خواهد (نیاز به `libcap2-bin` و polkit).
- **حالت پروکسی:** پروکسی GNOME یا KDE را تنظیم می‌کند و هنگام قطع برمی‌گرداند. برنامه‌های دیگر می‌توانند از `127.0.0.1:1822` (‏HTTP) یا `127.0.0.1:1819` (‏SOCKS5) استفاده کنند؛ OpenRung، ‏Lantern و V2Ray هر دو را روی پورت SOCKS می‌دهند.
- تنظیمات و لاگ‌ها: `~/.config/8VPN`. آیکن سینی در GNOME به افزونه‌ی AppIndicator نیاز دارد.

### مجوز و سپاس
۸ وی‌پی‌ان تحت مجوز **GNU AGPL-3.0** است ([LICENSE](LICENSE)). از سازندگان پروژه‌های بالا سپاسگزاریم؛ مجوز دقیق هر کدام را در مخزن خودش ببینید.
- Firefox VPN در اینجا یک کلاینت **غیررسمی** است. Firefox و Mozilla علامت تجاری Mozilla هستند.
- OpenRung و Lantern شبکه‌های شخص ثالث‌اند و پروژه‌هایشان 8 VPN را نساخته یا تأیید نکرده‌اند.
- تلگرام: [@Clubapp8](https://t.me/Clubapp8)

</div>
