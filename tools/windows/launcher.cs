// AI-Lazy-Kit.exe：免安裝版點兩下的那個檔案（#5）。打包：tools/windows/build.ps1
// 只做一件事：執行旁邊的 tools\kit.ps1 app 打開視窗，等的時候顯示「正在打開…」。
// 其他的都在 kit.ps1（會自己更新；這個 EXE 不會），所以這裡盡量少寫。
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Reflection;
using System.Text;
using System.Threading;
using System.Windows.Forms;

[assembly: AssemblyTitle("AI Lazy Kit")]
[assembly: AssemblyProduct("AI Lazy Kit")]
[assembly: AssemblyCompany("idea123tw")]
[assembly: AssemblyCopyright("(c) 2026 idea123tw. MIT License.")]

static class Launcher
{
    // 名稱、正在打開、還沒解壓縮、打不開
    static readonly Dictionary<string, string[]> Words = new Dictionary<string, string[]> {
        {"zh-TW", new[] {"AI 懶人包", "正在打開…第一次大約要 10 到 30 秒", "請先把 zip「全部解壓縮」，再打開解壓縮出來的資料夾裡的 AI-Lazy-Kit。", "沒有打開成功，最後的訊息："}},
        {"zh-CN", new[] {"AI 懒人包", "正在打开…第一次大约要 10 到 30 秒", "请先把 zip“全部解压缩”，再打开解压出来的文件夹里的 AI-Lazy-Kit。", "没有打开成功，最后的信息："}},
        {"en", new[] {"AI Lazy Kit", "Opening… The first time takes about 10 to 30 seconds", "Please extract the whole zip first (Extract All), then open AI-Lazy-Kit in the extracted folder.", "It could not be opened. Last messages:"}},
        {"ja", new[] {"AI Lazy Kit", "開いています… 初回は 10〜30 秒ほどかかります", "先に zip を「すべて展開」してから、展開したフォルダーの AI-Lazy-Kit を開いてください。", "開けませんでした。最後のメッセージ："}},
        {"ko", new[] {"AI Lazy Kit", "여는 중… 처음에는 10~30초쯤 걸립니다", "먼저 zip의 압축을 모두 푼 다음, 압축을 푼 폴더에 있는 AI-Lazy-Kit을 여세요.", "열지 못했습니다. 마지막 메시지:"}},
        {"es", new[] {"AI Lazy Kit", "Abriendo… La primera vez tarda de 10 a 30 segundos", "Primero extrae todo el zip (Extraer todo) y abre AI-Lazy-Kit en la carpeta extraída.", "No se pudo abrir. Últimos mensajes:"}},
        {"fr", new[] {"AI Lazy Kit", "Ouverture… La première fois prend 10 à 30 secondes", "Extrayez d’abord tout le zip (Extraire tout), puis ouvrez AI-Lazy-Kit dans le dossier extrait.", "Impossible de l’ouvrir. Derniers messages :"}},
        {"de", new[] {"AI Lazy Kit", "Wird geöffnet… Beim ersten Mal dauert es 10 bis 30 Sekunden", "Bitte entpacken Sie zuerst die ganze ZIP-Datei (Alle extrahieren) und öffnen Sie dann AI-Lazy-Kit im entpackten Ordner.", "Öffnen nicht möglich. Letzte Meldungen:"}},
        {"pt", new[] {"AI Lazy Kit", "Abrindo… Na primeira vez leva de 10 a 30 segundos", "Primeiro extraia o zip inteiro (Extrair tudo) e abra o AI-Lazy-Kit na pasta extraída.", "Não foi possível abrir. Últimas mensagens:"}},
        {"ru", new[] {"AI Lazy Kit", "Открывается… В первый раз это занимает 10–30 секунд", "Сначала распакуйте весь архив (Извлечь все), затем откройте AI-Lazy-Kit в распакованной папке.", "Не удалось открыть. Последние сообщения:"}},
        {"it", new[] {"AI Lazy Kit", "Apertura… La prima volta servono da 10 a 30 secondi", "Prima estrai tutto lo zip (Estrai tutto), poi apri AI-Lazy-Kit nella cartella estratta.", "Impossibile aprirlo. Ultimi messaggi:"}},
        {"vi", new[] {"AI Lazy Kit", "Đang mở… Lần đầu mất khoảng 10 đến 30 giây", "Hãy giải nén toàn bộ tệp zip trước (Extract All), rồi mở AI-Lazy-Kit trong thư mục vừa giải nén.", "Không mở được. Thông báo cuối:"}},
        {"th", new[] {"AI Lazy Kit", "กำลังเปิด… ครั้งแรกใช้เวลาประมาณ 10 ถึง 30 วินาที", "โปรดแยกไฟล์ zip ทั้งหมดก่อน (Extract All) แล้วเปิด AI-Lazy-Kit ในโฟลเดอร์ที่แยกออกมา", "เปิดไม่สำเร็จ ข้อความล่าสุด:"}},
        {"id", new[] {"AI Lazy Kit", "Sedang membuka… Pertama kali perlu 10 sampai 30 detik", "Ekstrak dulu seluruh zip (Extract All), lalu buka AI-Lazy-Kit di folder hasil ekstrak.", "Tidak dapat dibuka. Pesan terakhir:"}},
    };

    static string[] Pick()
    {
        CultureInfo c = CultureInfo.CurrentUICulture;
        string code = c.TwoLetterISOLanguageName;
        if (code == "zh")
            code = c.Name.Contains("Hant") || c.Name.EndsWith("TW") || c.Name.EndsWith("HK") || c.Name.EndsWith("MO") ? "zh-TW" : "zh-CN";
        return Words.ContainsKey(code) ? Words[code] : Words["en"];
    }

    [STAThread]
    static int Main(string[] args)
    {
        Application.EnableVisualStyles();
        string[] t = Pick();
        string here = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        string script = Path.Combine(here, "tools", "kit.ps1");
        if (!File.Exists(script) || !File.Exists(Path.Combine(here, "runtime", "uv.exe")))
        {
            MessageBox.Show(t[2], t[0], MessageBoxButtons.OK, MessageBoxIcon.Information);
            return 1;
        }

        List<string> lines = new List<string>();
        Process p = new Process();
        p.StartInfo.FileName = Path.Combine(Environment.SystemDirectory, @"WindowsPowerShell\v1.0\powershell.exe");
        p.StartInfo.Arguments = "-NoProfile -ExecutionPolicy Bypass -File \"" + script + "\" app";
        p.StartInfo.WorkingDirectory = here;
        p.StartInfo.UseShellExecute = false;
        p.StartInfo.CreateNoWindow = true;
        p.StartInfo.RedirectStandardOutput = true;
        p.StartInfo.StandardOutputEncoding = Encoding.UTF8;
        p.StartInfo.EnvironmentVariables.Remove("PSModulePath");  // 從 PowerShell 7 打開的話，5.1 會載到 7 的模組
        p.OutputDataReceived += (s, e) => { if (!string.IsNullOrWhiteSpace(e.Data)) lock (lines) lines.Add(e.Data); };

        Form f = new Form {
            Text = t[0], ClientSize = new Size(440, 110), FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false,
            MinimizeBox = false, ControlBox = false, StartPosition = FormStartPosition.CenterScreen, BackColor = Color.White,
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath), Font = new Font(SystemFonts.MessageBoxFont.FontFamily, 10.5f),
            AutoScaleMode = AutoScaleMode.Dpi, AutoScaleDimensions = new SizeF(96, 96)
        };
        f.Controls.Add(new Label { Text = t[1], Bounds = new Rectangle(24, 18, 392, 46), TextAlign = ContentAlignment.MiddleLeft });
        f.Controls.Add(new ProgressBar { Bounds = new Rectangle(24, 72, 392, 14), Style = ProgressBarStyle.Marquee, MarqueeAnimationSpeed = 25 });
        int code = 1;
        f.Shown += (s, e) => {
            Thread w = new Thread(() => {
                try {
                    p.Start();
                    p.BeginOutputReadLine();
                    p.WaitForExit();
                    code = p.ExitCode;
                } catch (Exception x) { lock (lines) lines.Add(x.Message); }
                f.BeginInvoke((Action)f.Close);
            });
            w.IsBackground = true;
            w.Start();
        };
        Application.Run(f);
        if (code != 0)
        {
            string tail = string.Join("\n", lines.GetRange(Math.Max(0, lines.Count - 8), Math.Min(8, lines.Count)).ToArray());
            MessageBox.Show(t[3] + "\n\n" + tail, t[0], MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }
        return code;
    }
}
