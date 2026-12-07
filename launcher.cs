// WoR Bot.exe — запускает окно бота (wor_gui.py) из своей папки без консоли.
// Параметры передаются дальше (например --tray: старт свёрнутым в трей для автозапуска).
// «Уже запущено» проверяет сама программа: повторный запуск просто показывает открытое окно.
using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Windows.Forms;

[assembly: System.Reflection.AssemblyTitle("Watcher of Realms бот")]
[assembly: System.Reflection.AssemblyProduct("WoR Bot")]
[assembly: System.Reflection.AssemblyVersion("1.1.0.0")]

static class Launcher
{
    [STAThread]
    static void Main(string[] args)
    {
        string dir = AppDomain.CurrentDomain.BaseDirectory;
        string gui = Path.Combine(dir, "wor_gui.py");
        if (!File.Exists(gui))
        {
            MessageBox.Show("Не найден wor_gui.py рядом с WoR Bot.exe:\n" + dir, "WoR Bot",
                            MessageBoxButtons.OK, MessageBoxIcon.Error);
            return;
        }
        string extra = string.Join(" ", args.Select(a => "\"" + a + "\""));
        foreach (var exe in new[] { "pythonw.exe", "pyw.exe" })
        {
            try
            {
                var psi = new ProcessStartInfo(exe, "-I -X utf8 \"" + gui + "\" " + extra)
                {
                    WorkingDirectory = dir,
                    UseShellExecute = true
                };
                Process.Start(psi);
                return;
            }
            catch { }
        }
        MessageBox.Show("Не найден Python 3. Установите его с python.org и отметьте \"Add python.exe to PATH\".",
                        "WoR Bot", MessageBoxButtons.OK, MessageBoxIcon.Error);
    }
}
