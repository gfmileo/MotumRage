// Runs motum.py inside this program instead of in Python's, so that docks, pins and the Task Manager show MotumRege.
// MotumRege.bat builds it into .venv\Scripts, where Python finds the packages by the program's place.
using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;

[assembly: AssemblyTitle("MotumRege")]
[assembly: AssemblyProduct("MotumRege")]

static class Program {
    [DllImport("kernel32", CharSet = CharSet.Unicode)]
    static extern bool SetDllDirectory(string folder);

    [DllImport("python312", CharSet = CharSet.Unicode, CallingConvention = CallingConvention.Cdecl)]
    static extern int Py_Main(int count, string[] args);

    [STAThread]
    static int Main() {
        string exe = Assembly.GetExecutingAssembly().Location;
        string venv = Path.GetDirectoryName(Path.GetDirectoryName(exe)), app = Path.GetDirectoryName(venv);
        string home = File.ReadLines(Path.Combine(venv, "pyvenv.cfg")).First(line => line.StartsWith("home")).Split(new[] { '=' }, 2)[1].Trim();
        SetDllDirectory(home);
        Directory.SetCurrentDirectory(app);
        return Py_Main(2, new[] { exe, Path.Combine(app, "motum.py") });
    }
}
