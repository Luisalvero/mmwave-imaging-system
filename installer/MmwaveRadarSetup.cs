// mmWave Imaging System setup program.
// The repository is embedded as repo.zip. The program extracts it to an install folder and runs
// setup\Setup-RadarPC.ps1 from there. Built by installer\Build-Installer.ps1 with the C# compiler
// that ships with Windows (.NET Framework 4.x), so no extra tools are needed.
//
// Usage:  MmwaveRadarSetup.exe [--dir <folder>] [--yes] [Setup-RadarPC.ps1 options...]
//   --dir <folder>   install folder (default C:\mmwave-imaging-system)
//   --yes            no questions and no pause at the end
//   anything else    passed on to Setup-RadarPC.ps1, e.g. -AdapterName "Ethernet 2" or -CheckOnly
using System;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Text;

[assembly: AssemblyTitle("mmWave Imaging System Setup")]
[assembly: AssemblyProduct("mmWave Imaging System")]
[assembly: AssemblyCompany("Team 26")]
[assembly: AssemblyVersion("1.0.0.0")]
[assembly: AssemblyFileVersion("1.0.0.0")]

static class Program
{
    const string DefaultDir = @"C:\mmwave-imaging-system";

    static int Main(string[] args)
    {
        Console.Title = "mmWave Imaging System Setup";
        string dir = null;
        bool yes = false;
        var passOn = new StringBuilder();
        for (int i = 0; i < args.Length; i++)
        {
            if (args[i] == "--dir" && i + 1 < args.Length) { dir = args[++i]; continue; }
            if (args[i] == "--yes") { yes = true; continue; }
            passOn.Append(' ').Append(Quote(args[i]));
        }

        Console.WriteLine("mmWave Imaging System (IWR6843AOP + DCA1000) setup");
        Console.WriteLine("Version " + Assembly.GetExecutingAssembly().GetName().Version.ToString(3));
        Console.WriteLine();
        Console.WriteLine("Before you continue, plug in the hardware if you have it:");
        Console.WriteLine("  - DCA1000 J1 USB and the IWR6843AOP micro-USB (next to the antenna) to this PC");
        Console.WriteLine("  - DCA1000 Ethernet to this PC, and 5 V power to the DCA1000");
        Console.WriteLine("Setup also works without hardware; the final check will list what is missing.");
        Console.WriteLine();

        if (dir == null)
        {
            dir = DefaultDir;
            if (!yes)
            {
                Console.Write("Install folder [" + DefaultDir + "]: ");
                string answer = Console.ReadLine();
                if (!string.IsNullOrWhiteSpace(answer)) dir = answer.Trim().Trim('"');
            }
        }

        try
        {
            dir = Path.GetFullPath(dir);
            Console.WriteLine();
            Console.WriteLine("Extracting project files to " + dir + " ...");
            int count = Extract(dir);
            Console.WriteLine("  " + count + " files written. Your own data, logs and captures are kept.");
        }
        catch (Exception e)
        {
            Console.WriteLine("Could not extract the project files: " + e.Message);
            Finish(yes);
            return 1;
        }

        // Vendor installers placed next to this program (for example in Downloads) are used directly.
        string given = passOn.ToString();
        bool checkOnly = given.IndexOf("-CheckOnly", StringComparison.OrdinalIgnoreCase) >= 0;
        string exeDir = AppDomain.CurrentDomain.BaseDirectory.TrimEnd('\\');
        string installerDir = Path.Combine(dir, "installers");
        if (given.IndexOf("-InstallerDir", StringComparison.OrdinalIgnoreCase) < 0 &&
            (Directory.GetFiles(exeDir, "MCR_R2015aSP1_win32_installer.exe").Length > 0 ||
             Directory.GetFiles(exeDir, "mmwave_studio_02_01_01_00*.exe").Length > 0))
        {
            installerDir = exeDir;
            passOn.Append(" -InstallerDir ").Append(Quote(exeDir));
            Console.WriteLine("Using vendor installers found in " + exeDir);
        }
        string mcr = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ProgramFilesX86),
                                  @"MATLAB\MATLAB Runtime\v851\runtime\win32");
        if (!checkOnly && !Directory.Exists(mcr) &&
            given.IndexOf("-DownloadMatlabRuntime", StringComparison.OrdinalIgnoreCase) < 0 &&
            !File.Exists(Path.Combine(installerDir, "MCR_R2015aSP1_win32_installer.exe")))
        {
            bool download = yes;
            if (!yes)
            {
                Console.WriteLine();
                Console.WriteLine("mmWave Studio needs the MATLAB Runtime 8.5.1 (32-bit), which is not installed.");
                Console.Write("Download it from MathWorks now (about 690 MB)? [Y/n]: ");
                string a = Console.ReadLine();
                download = string.IsNullOrWhiteSpace(a) || a.Trim().StartsWith("y", StringComparison.OrdinalIgnoreCase);
            }
            if (download) passOn.Append(" -DownloadMatlabRuntime");
        }

        string powershell = Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System),
                                         @"WindowsPowerShell\v1.0\powershell.exe");
        string script = Path.Combine(dir, @"setup\Setup-RadarPC.ps1");
        var psi = new ProcessStartInfo(powershell,
            "-NoProfile -ExecutionPolicy Bypass -File " + Quote(script) + passOn.ToString());
        psi.UseShellExecute = false;
        psi.WorkingDirectory = dir;
        int code;
        using (Process p = Process.Start(psi))
        {
            p.WaitForExit();
            code = p.ExitCode;
        }

        Console.WriteLine();
        if (code == 0)
        {
            Console.WriteLine("Setup finished. Project folder: " + dir);
            Console.WriteLine("Start the demo with the \"Radar Demo\" shortcut on the desktop,");
            Console.WriteLine("or run scripts\\Start-Demo.ps1. Documentation is in the docs folder.");
        }
        else
        {
            Console.WriteLine("Setup stopped with an error (exit code " + code + "). The log is in " + Path.Combine(dir, "logs"));
            Console.WriteLine("Fix the reported problem and run this program again; finished steps are skipped.");
        }
        Finish(yes);
        return code;
    }

    static int Extract(string dir)
    {
        string root = dir.TrimEnd('\\') + "\\";
        Directory.CreateDirectory(dir);
        int count = 0;
        using (Stream s = Assembly.GetExecutingAssembly().GetManifestResourceStream("repo.zip"))
        {
            if (s == null) throw new InvalidOperationException("embedded project archive is missing");
            using (var zip = new ZipArchive(s, ZipArchiveMode.Read))
            {
                foreach (ZipArchiveEntry entry in zip.Entries)
                {
                    string target = Path.GetFullPath(Path.Combine(dir, entry.FullName.Replace('/', '\\')));
                    if (!target.StartsWith(root, StringComparison.OrdinalIgnoreCase)) continue;   // stay inside dir
                    if (entry.FullName.EndsWith("/")) { Directory.CreateDirectory(target); continue; }
                    Directory.CreateDirectory(Path.GetDirectoryName(target));
                    entry.ExtractToFile(target, true);
                    count++;
                }
            }
        }
        return count;
    }

    static string Quote(string arg)
    {
        if (arg.Length > 0 && arg.IndexOfAny(new[] { ' ', '\t', '"' }) < 0) return arg;
        return "\"" + arg.Replace("\"", "\\\"") + "\"";
    }

    static void Finish(bool yes)
    {
        if (yes) return;
        Console.WriteLine();
        Console.Write("Press Enter to close.");
        Console.ReadLine();
    }
}
