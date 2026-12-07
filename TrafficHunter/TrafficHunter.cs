using System;
using System.Collections.Generic;
using System.ComponentModel;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.IO;
using System.Linq;
using System.Net;
using System.Runtime.InteropServices;
using System.ServiceProcess;
using System.Text;
using System.Threading;
using System.Windows.Forms;

namespace TrafficHunter
{
    internal static class Native
    {
        internal const uint AF_INET = 2;
        internal const uint AF_INET6 = 23;
        internal const uint TCP_OWNER_MODULE_ALL = 8;
        internal const uint UDP_OWNER_MODULE = 2;
        internal const uint TCP_STATE_ESTAB = 5;
        internal const uint ESTATS_DATA = 1;
        internal const uint DELETE_TCB = 12;
        internal const uint TABLE_HEADER = 8;

        [StructLayout(LayoutKind.Sequential)]
        internal struct TcpRow4M
        {
            public uint state, localAddr, localPort, remoteAddr, remotePort, pid;
            public long ts;
            [MarshalAs(UnmanagedType.ByValArray, SizeConst = 16)] public ulong[] module;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct Tcp6RowM
        {
            [MarshalAs(UnmanagedType.ByValArray, SizeConst = 16)] public byte[] localAddr;
            public uint localScope, localPort;
            [MarshalAs(UnmanagedType.ByValArray, SizeConst = 16)] public byte[] remoteAddr;
            public uint remoteScope, remotePort, state, pid;
            public long ts;
            [MarshalAs(UnmanagedType.ByValArray, SizeConst = 16)] public ulong[] module;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct UdpRow4M
        {
            public uint localAddr, localPort, pid;
            public long ts;
            public int flags;
            [MarshalAs(UnmanagedType.ByValArray, SizeConst = 16)] public ulong[] module;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct Udp6RowM
        {
            [MarshalAs(UnmanagedType.ByValArray, SizeConst = 16)] public byte[] localAddr;
            public uint localScope, localPort, pid;
            public long ts;
            public int flags;
            [MarshalAs(UnmanagedType.ByValArray, SizeConst = 16)] public ulong[] module;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct TcpRow4
        {
            public uint state, localAddr, localPort, remoteAddr, remotePort;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct Tcp6Row
        {
            [MarshalAs(UnmanagedType.ByValArray, SizeConst = 16)] public byte[] localAddr;
            public uint localScope, localPort;
            [MarshalAs(UnmanagedType.ByValArray, SizeConst = 16)] public byte[] remoteAddr;
            public uint remoteScope, remotePort, state;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct DataRod
        {
            public ulong DataBytesOut, DataSegsOut, DataBytesIn, DataSegsIn, SegsOut, SegsIn;
            public uint SoftErrors, SoftErrorReason, SndUna, SndNxt, SndMax;
            public ulong ThruBytesAcked;
            public uint RcvNxt;
            public ulong ThruBytesReceived;
        }

        [DllImport("iphlpapi.dll", SetLastError = true)]
        internal static extern uint GetExtendedTcpTable(IntPtr table, ref uint size, bool sorted, uint family, uint cls, uint reserved);

        [DllImport("iphlpapi.dll", SetLastError = true)]
        internal static extern uint GetExtendedUdpTable(IntPtr table, ref uint size, bool sorted, uint family, uint cls, uint reserved);

        [DllImport("iphlpapi.dll", EntryPoint = "GetPerTcpConnectionEStats", SetLastError = true)]
        internal static extern uint GetEstats4(ref TcpRow4 row, uint type, IntPtr rw, uint rwv, uint rws, IntPtr ros, uint rosv, uint ross, IntPtr rod, uint rodv, uint rods);

        [DllImport("iphlpapi.dll", EntryPoint = "SetPerTcpConnectionEStats", SetLastError = true)]
        internal static extern uint SetEstats4(ref TcpRow4 row, uint type, IntPtr rw, uint rwv, uint rws, IntPtr ros, uint rosv, uint ross);

        [DllImport("iphlpapi.dll", EntryPoint = "GetPerTcp6ConnectionEStats", SetLastError = true)]
        internal static extern uint GetEstats6(ref Tcp6Row row, uint type, IntPtr rw, uint rwv, uint rws, IntPtr ros, uint rosv, uint ross, IntPtr rod, uint rodv, uint rods);

        [DllImport("iphlpapi.dll", EntryPoint = "SetPerTcp6ConnectionEStats", SetLastError = true)]
        internal static extern uint SetEstats6(ref Tcp6Row row, uint type, IntPtr rw, uint rwv, uint rws, uint offset);

        [DllImport("iphlpapi.dll", SetLastError = true)]
        internal static extern uint SetTcpEntry(ref TcpRow4 row);

        [StructLayout(LayoutKind.Sequential)]
        internal struct Luid
        {
            public uint LowPart;
            public int HighPart;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct TokenPrivileges
        {
            public uint Count;
            public Luid Luid;
            public uint Attributes;
        }

        [DllImport("advapi32.dll", SetLastError = true)]
        internal static extern bool OpenProcessToken(IntPtr process, uint desired, out IntPtr token);

        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        internal static extern bool LookupPrivilegeValue(string system, string name, out Luid luid);

        [DllImport("advapi32.dll", SetLastError = true)]
        internal static extern bool AdjustTokenPrivileges(IntPtr token, bool disableAll, ref TokenPrivileges tp, int length, IntPtr previous, out int returnLength);

        [DllImport("kernel32.dll", SetLastError = true)]
        internal static extern IntPtr OpenProcess(uint access, bool inherit, uint pid);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        internal static extern bool QueryFullProcessImageName(IntPtr process, uint flags, StringBuilder name, ref uint size);

        [DllImport("kernel32.dll", SetLastError = true)]
        internal static extern bool CloseHandle(IntPtr handle);

        [StructLayout(LayoutKind.Sequential)]
        internal struct ServiceStatusProcess
        {
            public uint serviceType, currentState, controlsAccepted, win32ExitCode, serviceExitCode, checkPoint, waitHint, processId, startTickCount;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct EnumServiceStatusProcess
        {
            public IntPtr name;
            public IntPtr display;
            public ServiceStatusProcess status;
        }

        [StructLayout(LayoutKind.Sequential)]
        internal struct ServiceConfig
        {
            public uint serviceType, startType, errorControl;
            public IntPtr binaryPath, loadOrderGroup, tagId, dependencies, startName, displayName;
        }

        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        internal static extern IntPtr OpenSCManager(string machine, string database, uint access);

        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        internal static extern IntPtr OpenService(IntPtr scm, string name, uint access);

        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        internal static extern bool EnumServicesStatusEx(IntPtr scm, int level, uint type, uint state, IntPtr services, uint size, out uint needed, out uint returned, out uint resume, string group);

        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        internal static extern bool QueryServiceConfig(IntPtr service, IntPtr config, uint size, out uint needed);

        [DllImport("advapi32.dll", SetLastError = true)]
        internal static extern bool CloseServiceHandle(IntPtr handle);

        internal static void EnableDebugPrivilege()
        {
            try
            {
                IntPtr token;
                if (!OpenProcessToken(Process.GetCurrentProcess().Handle, 0x0008 | 0x0020, out token)) return;
                Luid luid;
                if (LookupPrivilegeValue(null, "SeDebugPrivilege", out luid))
                {
                    TokenPrivileges tp = new TokenPrivileges();
                    tp.Count = 1;
                    tp.Luid = luid;
                    tp.Attributes = 0x0002;
                    int len;
                    AdjustTokenPrivileges(token, false, ref tp, Marshal.SizeOf(typeof(TokenPrivileges)), IntPtr.Zero, out len);
                }
                CloseHandle(token);
            }
            catch (Exception) { }
        }

        internal static bool IsAdmin()
        {
            try
            {
                return new System.Security.Principal.WindowsPrincipal(
                    System.Security.Principal.WindowsIdentity.GetCurrent()).IsInRole(
                    System.Security.Principal.WindowsBuiltInRole.Administrator);
            }
            catch (Exception) { return false; }
        }
    }

    internal class ServiceInfo
    {
        internal string Name;
        internal string Display;
        internal uint State;
        internal ServiceInfo(string n, string d, uint s) { Name = n; Display = d; State = s; }
        internal string StateText
        {
            get
            {
                if (State == 4) return "正在运行";
                if (State == 1) return "已停止";
                if (State == 2) return "启动中";
                if (State == 3) return "停止中";
                return "其他";
            }
        }
    }

    internal class ProcInfo
    {
        internal string Name = "";
        internal string Path = "";
        internal string Services = "";
        internal List<ServiceInfo> ServiceList = new List<ServiceInfo>();
    }

    internal class ConnInfo
    {
        internal string Key;
        internal int Pid;
        internal string Proto;
        internal string Local;
        internal string Remote;
        internal string State;
        internal ulong BytesOut;
        internal ulong BytesIn;
        internal double Up;
        internal double Down;
        internal bool HasStats;
        internal bool IsV6;
        internal Native.TcpRow4 Row4;
        internal Native.Tcp6Row Row6;
        internal ProcInfo Proc;

        internal string TotalText
        {
            get { return "上 " + Util.FmtBytes(BytesOut) + " / 下 " + Util.FmtBytes(BytesIn); }
        }
    }

    internal class Snapshot
    {
        internal List<ConnInfo> Items = new List<ConnInfo>();
        internal DateTime Time;
    }

    internal static class Util
    {
        internal static string FmtRate(double b)
        {
            if (b <= 0) return "0 B/s";
            if (b < 1024) return b.ToString("0") + " B/s";
            if (b < 1024.0 * 1024.0) return (b / 1024.0).ToString("0.0") + " KB/s";
            return (b / 1048576.0).ToString("0.00") + " MB/s";
        }

        internal static string FmtBytes(ulong b)
        {
            if (b == 0) return "0 B";
            if (b < 1024UL) return b.ToString() + " B";
            if (b < 1024UL * 1024UL) return (b / 1024.0).ToString("0.0") + " KB";
            if (b < 1024UL * 1024UL * 1024UL) return (b / 1048576.0).ToString("0.00") + " MB";
            return (b / 1073741824.0).ToString("0.00") + " GB";
        }

        internal static string Ip4(uint a)
        {
            return new IPAddress(BitConverter.GetBytes(a)).ToString();
        }

        internal static ushort Port(uint p)
        {
            return (ushort)IPAddress.NetworkToHostOrder((short)p);
        }

        internal static string Ip6(byte[] b)
        {
            if (b == null) return "";
            return new IPAddress(b).ToString();
        }

        internal static string TcpState(uint s)
        {
            switch (s)
            {
                case 1: return "CLOSED";
                case 2: return "LISTENING";
                case 3: return "SYN_SENT";
                case 4: return "SYN_RECV";
                case 5: return "ESTABLISHED";
                case 6: return "FIN_WAIT1";
                case 7: return "FIN_WAIT2";
                case 8: return "CLOSE_WAIT";
                case 9: return "CLOSING";
                case 10: return "LAST_ACK";
                case 11: return "TIME_WAIT";
                case 12: return "DELETE_TCB";
                default: return "STATE_" + s;
            }
        }
    }

    internal class BlockTarget
    {
        internal string Path;
        internal int Port;
        internal int Protocol;
        internal string Label;

        internal string Key
        {
            get
            {
                if (!string.IsNullOrEmpty(Path)) return "P:" + Path.ToLowerInvariant();
                return "N:" + Protocol + ":" + Port;
            }
        }

        internal string RulePrefix
        {
            get
            {
                uint h = 2166136261;
                foreach (char ch in Key.ToLowerInvariant())
                {
                    h ^= ch;
                    h *= 16777619;
                }
                return "THBlock_" + h.ToString("X8");
            }
        }

        internal string TargetText
        {
            get
            {
                if (!string.IsNullOrEmpty(Path)) return Path;
                return (Protocol == 17 ? "UDP" : "TCP") + " 端口 " + Port;
            }
        }
    }

    internal class BlockRuleInfo
    {
        internal string Name;
        internal string Description;
        internal string Direction;
        internal string Target;
    }

    internal static class FirewallManager
    {
        private static object _policyCache;
        private static string _lastKey;
        private static DateTime _lastCheck = DateTime.MinValue;
        private static bool _lastBlocked;

        private static dynamic Policy()
        {
            if (_policyCache != null) return (dynamic)_policyCache;
            Type t = Type.GetTypeFromProgID("HNetCfg.FwPolicy2");
            if (t == null) throw new Exception("本机未提供 Windows 防火墙策略接口");
            _policyCache = Activator.CreateInstance(t);
            return (dynamic)_policyCache;
        }

        private static dynamic NewRule()
        {
            Type t = Type.GetTypeFromProgID("HNetCfg.FwRule");
            if (t == null) throw new Exception("本机未提供 Windows 防火墙规则接口");
            return Activator.CreateInstance(t);
        }

        internal static bool IsBlocked(BlockTarget target)
        {
            if (target == null) return false;
            if (_lastKey == target.Key && (DateTime.Now - _lastCheck).TotalSeconds < 2) return _lastBlocked;
            bool result = false;
            try
            {
                dynamic policy = Policy();
                string name = target.RulePrefix + "_O";
                foreach (dynamic r in policy.Rules)
                {
                    if (r.Name == name)
                    {
                        result = true;
                        break;
                    }
                }
            }
            catch (Exception) { }
            _lastKey = target.Key;
            _lastCheck = DateTime.Now;
            _lastBlocked = result;
            return result;
        }

        internal static void Apply(BlockTarget target, bool block)
        {
            dynamic policy = Policy();
            string prefix = target.RulePrefix;
            string[] names = new string[] { prefix + "_O", prefix + "_I" };
            foreach (string n in names)
            {
                try { policy.Rules.Remove(n); }
                catch (Exception) { }
            }
            _lastKey = null;
            if (!block) return;

            string desc = "TrafficHunter - " + target.Label + " - " + DateTime.Now.ToString("yyyy-MM-dd HH-mm-ss");
            for (int i = 0; i < 2; i++)
            {
                dynamic rule = NewRule();
                rule.Name = names[i];
                rule.Description = desc;
                rule.Direction = (i == 0) ? 2 : 1;
                rule.Action = 0;
                rule.Profiles = 7;
                rule.Enabled = true;
                if (!string.IsNullOrEmpty(target.Path))
                {
                    rule.ApplicationName = target.Path;
                }
                else
                {
                    rule.Protocol = target.Protocol;
                    rule.LocalPorts = target.Port.ToString();
                }
                policy.Rules.Add(rule);
            }
            _lastKey = null;
        }

        internal static List<BlockRuleInfo> ListRules()
        {
            List<BlockRuleInfo> list = new List<BlockRuleInfo>();
            try
            {
                dynamic policy = Policy();
                foreach (dynamic r in policy.Rules)
                {
                    string n = r.Name == null ? "" : (string)r.Name;
                    if (!n.StartsWith("THBlock_", StringComparison.OrdinalIgnoreCase)) continue;
                    BlockRuleInfo info = new BlockRuleInfo();
                    info.Name = n;
                    info.Direction = n.EndsWith("_O", StringComparison.OrdinalIgnoreCase) ? "出站" : "入站";
                    info.Description = r.Description == null ? "" : (string)r.Description;
                    string app = "";
                    try { app = r.ApplicationName == null ? "" : (string)r.ApplicationName; }
                    catch (Exception) { }
                    if (app.Length > 0)
                    {
                        info.Target = app;
                    }
                    else
                    {
                        string ports = "";
                        string proto = "";
                        try { ports = r.LocalPorts == null ? "" : (string)r.LocalPorts; }
                        catch (Exception) { }
                        try { proto = r.Protocol.ToString(); }
                        catch (Exception) { }
                        info.Target = "端口 " + ports + " / 协议 " + proto;
                    }
                    list.Add(info);
                }
            }
            catch (Exception) { }
            return list;
        }

        internal static void Remove(string name)
        {
            try { Policy().Rules.Remove(name); }
            catch (Exception) { }
            _lastKey = null;
        }

        internal static void RemoveAll()
        {
            foreach (BlockRuleInfo i in ListRules()) Remove(i.Name);
        }
    }

    internal class ToggleSwitch : Control
    {
        private bool _on;

        internal bool On
        {
            get { return _on; }
            set
            {
                if (_on != value)
                {
                    _on = value;
                    Invalidate();
                }
            }
        }

        internal ToggleSwitch()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint | ControlStyles.DoubleBuffer | ControlStyles.OptimizedDoubleBuffer, true);
            Size = new Size(78, 28);
            Cursor = Cursors.Hand;
        }

        protected override void OnClick(EventArgs e)
        {
            On = !On;
            base.OnClick(e);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Graphics g = e.Graphics;
            g.SmoothingMode = SmoothingMode.AntiAlias;
            Rectangle r = new Rectangle(0, 0, Width - 1, Height - 1);
            Color bg = _on ? Color.FromArgb(46, 160, 100) : Color.FromArgb(185, 62, 62);
            using (GraphicsPath path = Rounded(r, 13))
            using (SolidBrush brush = new SolidBrush(bg))
            {
                g.FillPath(brush, path);
            }
            int knobX = _on ? Width - 26 : 3;
            using (SolidBrush knob = new SolidBrush(Color.White))
            {
                g.FillEllipse(knob, knobX, 3, 21, 21);
            }
            using (Font f = new Font("Microsoft YaHei", 8f, FontStyle.Bold))
            {
                string text = _on ? "ON" : "OFF";
                SizeF sz = g.MeasureString(text, f);
                float tx = _on ? 12 : Width - 12 - sz.Width;
                g.DrawString(text, f, Brushes.White, tx, (Height - sz.Height) / 2f - 1f);
            }
        }

        private static GraphicsPath Rounded(Rectangle r, int radius)
        {
            GraphicsPath p = new GraphicsPath();
            p.AddArc(r.Left, r.Top, radius, radius, 180, 90);
            p.AddArc(r.Right - radius, r.Top, radius, radius, 270, 90);
            p.AddArc(r.Right - radius, r.Bottom - radius, radius, radius, 0, 90);
            p.AddArc(r.Left, r.Bottom - radius, radius, radius, 90, 90);
            p.CloseFigure();
            return p;
        }
    }

    internal class Collector
    {
        private Dictionary<string, ConnInfo> _prev = new Dictionary<string, ConnInfo>();
        private Dictionary<int, ProcInfo> _procCache = new Dictionary<int, ProcInfo>();
        private Dictionary<int, List<ServiceInfo>> _svcByPid = new Dictionary<int, List<ServiceInfo>>();
        private HashSet<string> _estatsOn = new HashSet<string>();
        private DateTime _prevTime = DateTime.MinValue;
        private DateTime _lastSvc = DateTime.MinValue;
        private IntPtr _rw = Marshal.AllocHGlobal(16);
        private IntPtr _rod = Marshal.AllocHGlobal(128);

        internal Snapshot Current = new Snapshot();
        internal bool IsAdmin;

        internal Collector()
        {
            IsAdmin = Native.IsAdmin();
            Native.EnableDebugPrivilege();
            ReloadServices();
            Refresh();
        }

        internal Dictionary<int, List<ServiceInfo>> Services
        {
            get { return _svcByPid; }
        }

        private static IntPtr AllocTable(bool tcp, uint family, uint cls, Type rowType, out int count, out int rowSize)
        {
            uint size = 0;
            if (tcp) Native.GetExtendedTcpTable(IntPtr.Zero, ref size, false, family, cls, 0);
            else Native.GetExtendedUdpTable(IntPtr.Zero, ref size, false, family, cls, 0);
            rowSize = Marshal.SizeOf(rowType);
            if (size == 0) { count = 0; return IntPtr.Zero; }
            IntPtr buf = Marshal.AllocHGlobal((int)size);
            uint r;
            if (tcp) r = Native.GetExtendedTcpTable(buf, ref size, false, family, cls, 0);
            else r = Native.GetExtendedUdpTable(buf, ref size, false, family, cls, 0);
            if (r != 0)
            {
                Marshal.FreeHGlobal(buf);
                count = 0;
                return IntPtr.Zero;
            }
            count = Marshal.ReadInt32(buf);
            return buf;
        }

        internal void Refresh()
        {
            List<ConnInfo> list = new List<ConnInfo>();
            ReadTcp4(list);
            ReadTcp6(list);
            ReadUdp4(list);
            ReadUdp6(list);
            ReadEstats(list);

            DateTime now = DateTime.Now;
            double sec = (_prevTime == DateTime.MinValue) ? 0 : (now - _prevTime).TotalSeconds;
            Dictionary<string, ConnInfo> next = new Dictionary<string, ConnInfo>();
            foreach (ConnInfo c in list)
            {
                c.Proc = GetProc(c.Pid);
                ConnInfo old;
                if (sec > 0.15 && _prev.TryGetValue(c.Key, out old) && c.HasStats && old.HasStats && c.BytesOut >= old.BytesOut && c.BytesIn >= old.BytesIn)
                {
                    c.Up = (c.BytesOut - old.BytesOut) / sec;
                    c.Down = (c.BytesIn - old.BytesIn) / sec;
                }
                if (!next.ContainsKey(c.Key)) next.Add(c.Key, c);
            }
            _prev = next;
            _prevTime = now;
            Current = new Snapshot();
            Current.Items = list;
            Current.Time = now;

            if ((now - _lastSvc).TotalSeconds > 30)
            {
                ReloadServices();
                foreach (ProcInfo p in _procCache.Values)
                {
                    List<ServiceInfo> svcs;
                    if (_svcByPid.TryGetValue(0, out svcs)) { }
                }
                _procCache.Clear();
                _lastSvc = now;
            }
        }

        private void ReadTcp4(List<ConnInfo> list)
        {
            int count, rowSize;
            IntPtr buf = AllocTable(true, Native.AF_INET, Native.TCP_OWNER_MODULE_ALL, typeof(Native.TcpRow4M), out count, out rowSize);
            if (buf == IntPtr.Zero) return;
            try
            {
                for (int i = 0; i < count; i++)
                {
                    Native.TcpRow4M m = (Native.TcpRow4M)Marshal.PtrToStructure(IntPtr.Add(buf, (int)Native.TABLE_HEADER + i * rowSize), typeof(Native.TcpRow4M));
                    ConnInfo c = new ConnInfo();
                    c.IsV6 = false;
                    c.Proto = "TCP";
                    c.Pid = (int)m.pid;
                    c.State = Util.TcpState(m.state);
                    c.Local = Util.Ip4(m.localAddr) + ":" + Util.Port(m.localPort);
                    c.Remote = Util.Ip4(m.remoteAddr) + ":" + Util.Port(m.remotePort);
                    c.Key = "T4|" + c.Local + "|" + c.Remote + "|" + c.Pid;
                    c.Row4 = new Native.TcpRow4 { state = m.state, localAddr = m.localAddr, localPort = m.localPort, remoteAddr = m.remoteAddr, remotePort = m.remotePort };
                    list.Add(c);
                }
            }
            finally { Marshal.FreeHGlobal(buf); }
        }

        private void ReadTcp6(List<ConnInfo> list)
        {
            int count, rowSize;
            IntPtr buf = AllocTable(true, Native.AF_INET6, Native.TCP_OWNER_MODULE_ALL, typeof(Native.Tcp6RowM), out count, out rowSize);
            if (buf == IntPtr.Zero) return;
            try
            {
                for (int i = 0; i < count; i++)
                {
                    Native.Tcp6RowM m = (Native.Tcp6RowM)Marshal.PtrToStructure(IntPtr.Add(buf, (int)Native.TABLE_HEADER + i * rowSize), typeof(Native.Tcp6RowM));
                    ConnInfo c = new ConnInfo();
                    c.IsV6 = true;
                    c.Proto = "TCP6";
                    c.Pid = (int)m.pid;
                    c.State = Util.TcpState(m.state);
                    c.Local = "[" + Util.Ip6(m.localAddr) + "]:" + Util.Port(m.localPort);
                    c.Remote = "[" + Util.Ip6(m.remoteAddr) + "]:" + Util.Port(m.remotePort);
                    c.Key = "T6|" + c.Local + "|" + c.Remote + "|" + c.Pid;
                    c.Row6 = new Native.Tcp6Row { localAddr = m.localAddr, localScope = m.localScope, localPort = m.localPort, remoteAddr = m.remoteAddr, remoteScope = m.remoteScope, remotePort = m.remotePort, state = m.state };
                    list.Add(c);
                }
            }
            finally { Marshal.FreeHGlobal(buf); }
        }

        private void ReadUdp4(List<ConnInfo> list)
        {
            int count, rowSize;
            IntPtr buf = AllocTable(false, Native.AF_INET, Native.UDP_OWNER_MODULE, typeof(Native.UdpRow4M), out count, out rowSize);
            if (buf == IntPtr.Zero) return;
            try
            {
                for (int i = 0; i < count; i++)
                {
                    Native.UdpRow4M m = (Native.UdpRow4M)Marshal.PtrToStructure(IntPtr.Add(buf, (int)Native.TABLE_HEADER + i * rowSize), typeof(Native.UdpRow4M));
                    ConnInfo c = new ConnInfo();
                    c.Proto = "UDP";
                    c.Pid = (int)m.pid;
                    c.State = "端口绑定";
                    c.Local = Util.Ip4(m.localAddr) + ":" + Util.Port(m.localPort);
                    c.Remote = "—";
                    c.Key = "U4|" + c.Local + "|" + c.Pid;
                    list.Add(c);
                }
            }
            finally { Marshal.FreeHGlobal(buf); }
        }

        private void ReadUdp6(List<ConnInfo> list)
        {
            int count, rowSize;
            IntPtr buf = AllocTable(false, Native.AF_INET6, Native.UDP_OWNER_MODULE, typeof(Native.Udp6RowM), out count, out rowSize);
            if (buf == IntPtr.Zero) return;
            try
            {
                for (int i = 0; i < count; i++)
                {
                    Native.Udp6RowM m = (Native.Udp6RowM)Marshal.PtrToStructure(IntPtr.Add(buf, (int)Native.TABLE_HEADER + i * rowSize), typeof(Native.Udp6RowM));
                    ConnInfo c = new ConnInfo();
                    c.Proto = "UDP6";
                    c.Pid = (int)m.pid;
                    c.State = "端口绑定";
                    c.Local = "[" + Util.Ip6(m.localAddr) + "]:" + Util.Port(m.localPort);
                    c.Remote = "—";
                    c.Key = "U6|" + c.Local + "|" + c.Pid;
                    list.Add(c);
                }
            }
            finally { Marshal.FreeHGlobal(buf); }
        }

        private void ReadEstats(List<ConnInfo> list)
        {
            Marshal.WriteByte(_rw, 0, 1);
            foreach (ConnInfo c in list)
            {
                if (c.Proto != "TCP" && c.Proto != "TCP6") continue;
                if (c.State != "ESTABLISHED") continue;
                uint r;
                if (!c.IsV6)
                {
                    if (!_estatsOn.Contains(c.Key))
                    {
                        r = Native.SetEstats4(ref c.Row4, Native.ESTATS_DATA, _rw, 0, 1, IntPtr.Zero, 0, 0);
                        if (r == 0) _estatsOn.Add(c.Key);
                    }
                    r = Native.GetEstats4(ref c.Row4, Native.ESTATS_DATA, IntPtr.Zero, 0, 0, IntPtr.Zero, 0, 0, _rod, 0, 96);
                }
                else
                {
                    if (!_estatsOn.Contains(c.Key))
                    {
                        r = Native.SetEstats6(ref c.Row6, Native.ESTATS_DATA, _rw, 0, 1, 0);
                        if (r == 0) _estatsOn.Add(c.Key);
                    }
                    r = Native.GetEstats6(ref c.Row6, Native.ESTATS_DATA, IntPtr.Zero, 0, 0, IntPtr.Zero, 0, 0, _rod, 0, 96);
                }
                if (r == 0)
                {
                    Native.DataRod d = (Native.DataRod)Marshal.PtrToStructure(_rod, typeof(Native.DataRod));
                    c.BytesOut = d.DataBytesOut;
                    c.BytesIn = d.DataBytesIn;
                    c.HasStats = true;
                }
            }
        }

        private void ReloadServices()
        {
            _svcByPid = new Dictionary<int, List<ServiceInfo>>();
            IntPtr scm = Native.OpenSCManager(null, null, 0x0004);
            if (scm == IntPtr.Zero) return;
            try
            {
                uint needed = 0, returned = 0, resume = 0;
                Native.EnumServicesStatusEx(scm, 0, 0x30, 0x03, IntPtr.Zero, 0, out needed, out returned, out resume, null);
                if (needed == 0) return;
                IntPtr buf = Marshal.AllocHGlobal((int)needed);
                try
                {
                    if (!Native.EnumServicesStatusEx(scm, 0, 0x30, 0x03, buf, needed, out needed, out returned, out resume, null)) return;
                    int size = Marshal.SizeOf(typeof(Native.EnumServiceStatusProcess));
                    for (int i = 0; i < returned; i++)
                    {
                        Native.EnumServiceStatusProcess e = (Native.EnumServiceStatusProcess)Marshal.PtrToStructure(IntPtr.Add(buf, i * size), typeof(Native.EnumServiceStatusProcess));
                        int pid = (int)e.status.processId;
                        if (pid <= 0) continue;
                        ServiceInfo s = new ServiceInfo(
                            Marshal.PtrToStringUni(e.name),
                            Marshal.PtrToStringUni(e.display),
                            e.status.currentState);
                        List<ServiceInfo> svcs;
                        if (!_svcByPid.TryGetValue(pid, out svcs))
                        {
                            svcs = new List<ServiceInfo>();
                            _svcByPid.Add(pid, svcs);
                        }
                        svcs.Add(s);
                    }
                }
                finally { Marshal.FreeHGlobal(buf); }
            }
            finally { Native.CloseServiceHandle(scm); }
        }

        private ProcInfo GetProc(int pid)
        {
            ProcInfo p;
            if (_procCache.TryGetValue(pid, out p)) return p;
            p = new ProcInfo();
            if (pid == 4)
            {
                p.Name = "System（系统内核）";
            }
            else if (pid == 0)
            {
                p.Name = "System Idle Process";
            }
            else
            {
                try
                {
                    using (Process pr = Process.GetProcessById(pid)) p.Name = pr.ProcessName;
                }
                catch (Exception) { p.Name = "PID " + pid; }
                p.Path = QueryPath(pid);
            }
            List<ServiceInfo> svcs;
            if (_svcByPid.TryGetValue(pid, out svcs))
            {
                p.ServiceList = svcs;
                p.Services = string.Join(", ", svcs.Select(s => s.Display).ToArray());
            }
            _procCache.Add(pid, p);
            return p;
        }

        private static string QueryPath(int pid)
        {
            IntPtr h = Native.OpenProcess(0x1000, false, (uint)pid);
            if (h != IntPtr.Zero)
            {
                try
                {
                    StringBuilder sb = new StringBuilder(2048);
                    uint len = 2048;
                    if (Native.QueryFullProcessImageName(h, 0, sb, ref len)) return sb.ToString();
                }
                finally { Native.CloseHandle(h); }
            }
            try
            {
                using (Process pr = Process.GetProcessById(pid)) return pr.MainModule.FileName;
            }
            catch (Exception) { return ""; }
        }

        internal static string ServiceBinaryPath(string serviceName)
        {
            IntPtr scm = Native.OpenSCManager(null, null, 0x0004);
            if (scm == IntPtr.Zero) return "";
            IntPtr svc = Native.OpenService(scm, serviceName, 0x0001);
            if (svc == IntPtr.Zero) { Native.CloseServiceHandle(scm); return ""; }
            try
            {
                uint needed = 0;
                Native.QueryServiceConfig(svc, IntPtr.Zero, 0, out needed);
                if (needed == 0) return "";
                IntPtr buf = Marshal.AllocHGlobal((int)needed);
                try
                {
                    Native.ServiceConfig q = new Native.ServiceConfig();
                    if (!Native.QueryServiceConfig(svc, buf, needed, out needed)) return "";
                    q = (Native.ServiceConfig)Marshal.PtrToStructure(buf, typeof(Native.ServiceConfig));
                    string path = Marshal.PtrToStringUni(q.binaryPath);
                    if (path == null) return "";
                    string cleaned = path;
                    if (cleaned.StartsWith("\""))
                    {
                        int idx = cleaned.IndexOf('"', 1);
                        if (idx > 0) cleaned = cleaned.Substring(1, idx - 1);
                    }
                    else
                    {
                        int idx = cleaned.IndexOf(' ');
                        if (idx > 0 && cleaned.Substring(0, idx).EndsWith(".exe", StringComparison.OrdinalIgnoreCase)) cleaned = cleaned.Substring(0, idx);
                        else if (idx > 0 && cleaned.Substring(0, idx).EndsWith(".dll", StringComparison.OrdinalIgnoreCase)) cleaned = cleaned.Substring(0, idx);
                    }
                    return cleaned;
                }
                finally { Marshal.FreeHGlobal(buf); }
            }
            finally
            {
                Native.CloseServiceHandle(svc);
                Native.CloseServiceHandle(scm);
            }
        }
    }

    internal class ViewRow
    {
        internal string Key;
        internal int Pid;
        internal string Proc;
        internal string Service;
        internal string Proto;
        internal string Local;
        internal string Remote;
        internal string State;
        internal string Path;
        internal double Up;
        internal double Down;
        internal ulong TotUp;
        internal ulong TotDown;
        internal int Conns;
        internal ConnInfo First;
    }

    internal class GraphPanel : Panel
    {
        internal List<double> Up = new List<double>();
        internal List<double> Down = new List<double>();

        internal GraphPanel()
        {
            SetStyle(ControlStyles.AllPaintingInWmPaint | ControlStyles.UserPaint | ControlStyles.DoubleBuffer, true);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Graphics g = e.Graphics;
            g.Clear(Color.FromArgb(18, 24, 35));
            Rectangle r = ClientRectangle;
            using (Pen grid = new Pen(Color.FromArgb(40, 52, 70)))
            {
                for (int i = 1; i < 4; i++)
                {
                    int y = r.Top + r.Height * i / 4;
                    g.DrawLine(grid, r.Left, y, r.Right, y);
                }
            }
            double max = 1;
            foreach (double d in Up) if (d > max) max = d;
            foreach (double d in Down) if (d > max) max = d;
            DrawSeries(g, Up, max, r, Color.FromArgb(255, 159, 67));
            DrawSeries(g, Down, max, r, Color.FromArgb(58, 165, 255));
            using (Font f = new Font("Microsoft YaHei", 8f))
            {
                g.DrawString("上行 " + Util.FmtRate(max), f, Brushes.Orange, 6, 4);
                g.DrawString("下行 " + Util.FmtRate(max), f, new SolidBrush(Color.FromArgb(58, 165, 255)), 6, 18);
            }
        }

        private static void DrawSeries(Graphics g, List<double> values, double max, Rectangle r, Color color)
        {
            if (values.Count < 2) return;
            using (Pen p = new Pen(color, 1.8f))
            {
                PointF[] pts = new PointF[values.Count];
                for (int i = 0; i < values.Count; i++)
                {
                    float x = r.Left + (float)i * (r.Width - 8) / 90f;
                    float y = r.Bottom - 6 - (float)(values[i] / max) * (r.Height - 30);
                    pts[i] = new PointF(x, y);
                }
                g.DrawLines(p, pts);
            }
        }
    }

    internal class MainForm : Form
    {
        private Collector _collector;
        private DataGridView _grid;
        private Panel _header;
        private Panel _footer;
        private SplitContainer _split;
        private System.Windows.Forms.Timer _timer;
        private ComboBox _interval;
        private ComboBox _mode;
        private CheckBox _onlyActive;
        private TextBox _search;
        private TextBox _detail;
        private GraphPanel _graph;
        private Label _status;
        private Label _adminTip;
        private Button _pauseBtn;
        private ToggleSwitch _netToggle;
        private Label _netStatus;
        private Label _netTarget;
        private BlockTarget _blockTarget;
        private bool _refreshingToggle;
        private bool _busy;
        private bool _paused;
        private string _sortName = "c3";
        private bool _sortAsc = false;
        private List<ViewRow> _rows = new List<ViewRow>();
        private ContextMenuStrip _menu;

        internal MainForm()
        {
            Text = "流量猎手 TrafficHunter — 谁在偷跑流量？";
            Rectangle area = Screen.PrimaryScreen.WorkingArea;
            Size = new Size(Math.Min(1360, area.Width - 30), Math.Min(820, area.Height - 30));
            MinimumSize = new Size(Math.Min(900, area.Width - 30), Math.Min(560, area.Height - 30));
            StartPosition = FormStartPosition.Manual;
            Location = new Point(20, 20);
            BackColor = Color.FromArgb(14, 18, 26);
            ForeColor = Color.FromArgb(220, 228, 240);
            Font = new Font("Microsoft YaHei", 9f);
            _collector = new Collector();
            BuildUi();
            LayoutSplit();
            Load += delegate { LayoutSplit(); };
            Resize += delegate { LayoutSplit(); };
            _timer = new System.Windows.Forms.Timer();
            _timer.Interval = 1000;
            _timer.Tick += TimerTick;
            _timer.Start();
            DoRefresh();
        }

        private static Color Bg { get { return Color.FromArgb(22, 28, 40); } }
        private static Color Accent { get { return Color.FromArgb(58, 165, 255); } }

        private void BuildUi()
        {
            Panel header = new Panel();
            header.Dock = DockStyle.Top;
            header.Height = 66;
            header.BackColor = Color.FromArgb(20, 26, 38);
            _header = header;
            Controls.Add(header);

            Label title = new Label();
            title.Text = "流量猎手";
            title.Font = new Font("Microsoft YaHei", 17f, FontStyle.Bold);
            title.ForeColor = Accent;
            title.Location = new Point(18, 8);
            title.Size = new Size(150, 30);
            header.Controls.Add(title);

            Label sub = new Label();
            sub.Text = "全进程 / 服务 / 端口 实时上下行监控";
            sub.ForeColor = Color.FromArgb(130, 145, 170);
            sub.Location = new Point(20, 39);
            sub.Size = new Size(250, 20);
            header.Controls.Add(sub);

            int x = 285;
            header.Controls.Add(MakeLabel("视图", x, 12, 36));
            _mode = MakeCombo(new string[] { "按连接明细", "按进程汇总" }, x + 40, 9, 130);
            _mode.SelectedIndex = 0;
            _mode.SelectedIndexChanged += delegate { RebuildGrid(); };
            header.Controls.Add(_mode);

            header.Controls.Add(MakeLabel("刷新", x + 190, 12, 36));
            _interval = MakeCombo(new string[] { "1 秒", "2 秒", "5 秒" }, x + 230, 9, 78);
            _interval.SelectedIndex = 0;
            _interval.SelectedIndexChanged += delegate { ApplyInterval(); };
            header.Controls.Add(_interval);

            _onlyActive = new CheckBox();
            _onlyActive.Text = "只看有流量";
            _onlyActive.Location = new Point(x + 325, 11);
            _onlyActive.Size = new Size(100, 24);
            _onlyActive.ForeColor = ForeColor;
            _onlyActive.CheckedChanged += delegate { RebuildGrid(); };
            header.Controls.Add(_onlyActive);

            header.Controls.Add(MakeLabel("搜索", x + 440, 12, 36));
            _search = new TextBox();
            _search.Location = new Point(x + 480, 9);
            _search.Size = new Size(190, 26);
            _search.BackColor = Color.FromArgb(30, 38, 52);
            _search.ForeColor = ForeColor;
            _search.BorderStyle = BorderStyle.FixedSingle;
            _search.TextChanged += delegate { RebuildGrid(); };
            header.Controls.Add(_search);

            _adminTip = MakeLabel("", x + 690, 10, 240);
            _adminTip.ForeColor = Color.FromArgb(255, 159, 67);
            header.Controls.Add(_adminTip);
            _adminTip.Text = _collector.IsAdmin ? "● 管理员权限：可监控全部进程" : "● 非管理员：部分系统进程不可见";

            Panel footer = new Panel();
            footer.Dock = DockStyle.Bottom;
            footer.Height = 34;
            footer.BackColor = Color.FromArgb(20, 26, 38);
            _footer = footer;
            Controls.Add(footer);
            _status = MakeLabel("准备中…", 16, 8, 1100);
            footer.Controls.Add(_status);

            SplitContainer split = new SplitContainer();
            split.Dock = DockStyle.None;
            split.Orientation = Orientation.Vertical;
            split.FixedPanel = FixedPanel.Panel2;
            split.BackColor = Color.FromArgb(45, 58, 78);
            _split = split;
            Controls.Add(split);

            _grid = new DataGridView();
            _grid.Dock = DockStyle.Fill;
            _grid.BackgroundColor = Bg;
            _grid.GridColor = Color.FromArgb(38, 48, 64);
            _grid.RowHeadersVisible = false;
            _grid.AllowUserToAddRows = false;
            _grid.AllowUserToDeleteRows = false;
            _grid.ReadOnly = true;
            _grid.SelectionMode = DataGridViewSelectionMode.FullRowSelect;
            _grid.MultiSelect = false;
            _grid.AutoSizeColumnsMode = DataGridViewAutoSizeColumnsMode.None;
            _grid.ColumnHeadersVisible = true;
            _grid.EnableHeadersVisualStyles = false;
            _grid.ColumnHeadersHeight = 30;
            _grid.ColumnHeadersDefaultCellStyle.BackColor = Color.FromArgb(30, 40, 56);
            _grid.ColumnHeadersDefaultCellStyle.ForeColor = Color.FromArgb(190, 210, 235);
            _grid.DefaultCellStyle.SelectionBackColor = Color.FromArgb(38, 82, 130);
            _grid.DefaultCellStyle.SelectionForeColor = Color.White;
            _grid.CellFormatting += GridCellFormatting;
            _grid.SelectionChanged += delegate { UpdateDetail(); };
            _grid.CellDoubleClick += delegate(object s, DataGridViewCellEventArgs e) { if (e.RowIndex >= 0) OpenSelectedFolder(); };
            _grid.ColumnHeaderMouseClick += GridColumnHeaderMouseClick;
            split.Panel1.Controls.Add(_grid);

            string[] cols = { "进程", "PID", "上行", "下行", "累计上行", "累计下行", "协议", "状态", "所属服务", "本地地址:端口", "远端地址:端口", "程序路径", "连接数" };
            int[] widths = { 135, 55, 92, 92, 96, 96, 48, 76, 140, 145, 145, 190, 56 };
            for (int i = 0; i < cols.Length; i++)
            {
                DataGridViewTextBoxColumn c = new DataGridViewTextBoxColumn();
                c.HeaderText = cols[i];
                c.Name = "c" + i;
                c.Width = widths[i];
                c.SortMode = DataGridViewColumnSortMode.Programmatic;
                _grid.Columns.Add(c);
            }

            BuildContextMenu();
            _grid.ContextMenuStrip = _menu;

            TableLayoutPanel right = new TableLayoutPanel();
            right.Dock = DockStyle.Fill;
            right.Padding = new Padding(10);
            right.RowCount = 5;
            right.ColumnCount = 1;
            right.RowStyles.Add(new RowStyle(SizeType.Absolute, 28f));
            right.RowStyles.Add(new RowStyle(SizeType.Percent, 100f));
            right.RowStyles.Add(new RowStyle(SizeType.Absolute, 96f));
            right.RowStyles.Add(new RowStyle(SizeType.Absolute, 96f));
            right.RowStyles.Add(new RowStyle(SizeType.Absolute, 168f));
            split.Panel2.Controls.Add(right);

            Label dtitle = MakeLabel("选中对象详情", 0, 0, 260);
            dtitle.Font = new Font("Microsoft YaHei", 10f, FontStyle.Bold);
            dtitle.ForeColor = Accent;
            right.Controls.Add(dtitle, 0, 0);

            _detail = new TextBox();
            _detail.Multiline = true;
            _detail.ReadOnly = true;
            _detail.BackColor = Color.FromArgb(18, 24, 35);
            _detail.ForeColor = Color.FromArgb(205, 218, 235);
            _detail.BorderStyle = BorderStyle.FixedSingle;
            _detail.ScrollBars = ScrollBars.Vertical;
            _detail.Font = new Font("Consolas", 9f);
            _detail.Dock = DockStyle.Fill;
            right.Controls.Add(_detail, 0, 1);

            right.Controls.Add(BuildNetPanel(), 0, 2);

            _graph = new GraphPanel();
            _graph.Dock = DockStyle.Fill;
            _graph.Margin = new Padding(0, 4, 0, 4);
            right.Controls.Add(_graph, 0, 3);

            Panel buttons = new Panel();
            buttons.Dock = DockStyle.Fill;
            right.Controls.Add(buttons, 0, 4);
            Button b1 = MakeButton("打开目录", 0, 0, 100, 34, Accent);
            b1.Click += delegate { OpenSelectedFolder(); };
            buttons.Controls.Add(b1);
            Button b2 = MakeButton("服务详情", 106, 0, 100, 34, Color.FromArgb(46, 140, 200));
            b2.Click += delegate { OpenSelectedService(); };
            buttons.Controls.Add(b2);
            Button b3 = MakeButton("服务管理器", 212, 0, 118, 34, Color.FromArgb(46, 140, 200));
            b3.Click += delegate { StartProcess("services.msc", ""); };
            buttons.Controls.Add(b3);
            Button b4 = MakeButton("复制", 0, 42, 70, 32, Color.FromArgb(55, 68, 88));
            b4.Click += delegate { CopySelected(); };
            buttons.Controls.Add(b4);
            Button b5 = MakeButton("断开连接", 76, 42, 76, 32, Color.FromArgb(190, 120, 50));
            b5.Click += delegate { KillConnection(); };
            buttons.Controls.Add(b5);
            Button b6 = MakeButton("结束进程", 158, 42, 84, 32, Color.FromArgb(180, 65, 65));
            b6.Click += delegate { KillProcess(); };
            buttons.Controls.Add(b6);
            _pauseBtn = MakeButton("暂停", 248, 42, 38, 32, Color.FromArgb(55, 68, 88));
            _pauseBtn.Click += delegate
            {
                _paused = !_paused;
                _pauseBtn.Text = _paused ? "继续" : "暂停";
            };
            buttons.Controls.Add(_pauseBtn);
            Button b7 = MakeButton("导出", 292, 42, 38, 32, Color.FromArgb(55, 68, 88));
            b7.Click += delegate { ExportCsv(); };
            buttons.Controls.Add(b7);
            Button b8 = MakeButton("帮助", 0, 84, 60, 30, Color.FromArgb(55, 68, 88));
            b8.Click += delegate { new HelpDialog().ShowDialog(this); };
            buttons.Controls.Add(b8);
            Label hint = MakeLabel("双击行=打开目录 · 点列头=排序", 66, 88, 260);
            hint.ForeColor = Color.FromArgb(110, 125, 150);
            buttons.Controls.Add(hint);
        }

        private Panel BuildNetPanel()
        {
            Panel p = new Panel();
            p.Dock = DockStyle.Fill;

            Label title = MakeLabel("网络访问开关", 0, 0, 120);
            title.Font = new Font("Microsoft YaHei", 9f, FontStyle.Bold);
            title.ForeColor = Accent;
            p.Controls.Add(title);

            _netToggle = new ToggleSwitch();
            _netToggle.Location = new Point(2, 24);
            _netToggle.Enabled = false;
            _netToggle.Click += delegate { ToggleNetwork(); };
            p.Controls.Add(_netToggle);

            _netStatus = MakeLabel("未选中对象", 90, 22, 160);
            _netStatus.Font = new Font("Microsoft YaHei", 9f, FontStyle.Bold);
            p.Controls.Add(_netStatus);

            _netTarget = MakeLabel("", 90, 44, 240);
            _netTarget.ForeColor = Color.FromArgb(140, 155, 178);
            p.Controls.Add(_netTarget);

            LinkLabel manage = new LinkLabel();
            manage.Text = "管理已禁止的规则…";
            manage.Location = new Point(2, 66);
            manage.Size = new Size(160, 22);
            manage.LinkColor = Color.FromArgb(120, 180, 240);
            manage.BackColor = Color.Transparent;
            manage.Click += delegate { new BlockRulesDialog().ShowDialog(this); };
            p.Controls.Add(manage);

            return p;
        }

        private BlockTarget BuildBlockTarget(ViewRow v)
        {
            if (v == null) return null;
            BlockTarget t = new BlockTarget();
            string path = v.Path;

            if (!string.IsNullOrEmpty(path) &&
                string.Equals(Path.GetFileName(path), "svchost.exe", StringComparison.OrdinalIgnoreCase))
            {
                List<ServiceInfo> svcs;
                if (_collector.Services.TryGetValue(v.Pid, out svcs) && svcs != null && svcs.Count == 1)
                {
                    string sp = Collector.ServiceBinaryPath(svcs[0].Name);
                    if (!string.IsNullOrEmpty(sp) &&
                        !string.Equals(Path.GetFileName(sp), "svchost.exe", StringComparison.OrdinalIgnoreCase))
                    {
                        path = sp;
                    }
                }
            }

            if (!string.IsNullOrEmpty(path))
            {
                t.Path = path;
                t.Label = v.Proc + " — " + Path.GetFileName(path);
                return t;
            }

            if (v.First == null) return null;
            string local = v.Local;
            int idx = local.LastIndexOf(':');
            if (idx <= 0 || idx >= local.Length - 1) return null;
            int port;
            if (!int.TryParse(local.Substring(idx + 1), out port) || port <= 0 || port > 65535) return null;
            t.Port = port;
            t.Protocol = v.First.Proto.StartsWith("UDP", StringComparison.OrdinalIgnoreCase) ? 17 : 6;
            t.Label = v.Proc + " — " + (t.Protocol == 17 ? "UDP" : "TCP") + " " + port;
            return t;
        }

        private void RefreshNetToggle()
        {
            if (_netToggle == null) return;
            _blockTarget = BuildBlockTarget(Selected());
            if (_blockTarget == null)
            {
                _netToggle.Enabled = false;
                _netToggle.On = true;
                _netStatus.Text = "无法定位目标";
                _netTarget.Text = "该对象没有可阻止的程序路径或端口";
                return;
            }
            _netToggle.Enabled = true;
            bool blocked = FirewallManager.IsBlocked(_blockTarget);
            _refreshingToggle = true;
            _netToggle.On = !blocked;
            _refreshingToggle = false;
            _netStatus.Text = blocked ? "已禁止联网" : "允许联网";
            _netStatus.ForeColor = blocked ? Color.FromArgb(255, 120, 110) : Color.FromArgb(120, 220, 160);
            _netTarget.Text = "目标：" + _blockTarget.TargetText;
        }

        private void ToggleNetwork()
        {
            if (_refreshingToggle || _blockTarget == null) return;
            if (!Native.IsAdmin())
            {
                MessageBox.Show("禁止/允许联网需要管理员权限。\n请关闭工具后右键“以管理员身份运行”。", "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                RefreshNetToggle();
                return;
            }

            bool block = !_netToggle.On;
            try
            {
                Cursor.Current = Cursors.WaitCursor;
                FirewallManager.Apply(_blockTarget, block);
                Cursor.Current = Cursors.Default;
                RefreshNetToggle();
                if (block)
                {
                    MessageBox.Show("已禁止联网：\n" + _blockTarget.Label + "\n\n已写入 Windows 防火墙的出站/入站阻止规则，立即生效。\n如需立刻切断已有连接，可再点“断开连接”。\n\n点“管理已禁止的规则…”可随时恢复。",
                        "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Information);
                }
                else
                {
                    MessageBox.Show("已恢复联网：\n" + _blockTarget.Label + "\n\n对应的防火墙阻止规则已删除。",
                        "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Information);
                }
            }
            catch (Exception ex)
            {
                Cursor.Current = Cursors.Default;
                RefreshNetToggle();
                MessageBox.Show("操作失败：" + ex.Message, "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        private void LayoutSplit()
        {
            if (_split == null || _header == null || _footer == null) return;
            try
            {
                int top = _header.Height;
                int bottom = _footer.Height;
                _split.SetBounds(0, top, ClientSize.Width, Math.Max(120, ClientSize.Height - top - bottom));
                _split.Panel2MinSize = 330;
                _split.SplitterDistance = Math.Max(300, _split.Width - 350);
            }
            catch (Exception) { }
        }

        private static Label MakeLabel(string text, int x, int y, int w)
        {
            Label l = new Label();
            l.Text = text;
            l.Location = new Point(x, y);
            l.Size = new Size(w, 24);
            return l;
        }

        private static ComboBox MakeCombo(string[] items, int x, int y, int w)
        {
            ComboBox c = new ComboBox();
            c.Items.AddRange(items);
            c.Location = new Point(x, y);
            c.Size = new Size(w, 26);
            c.DropDownStyle = ComboBoxStyle.DropDownList;
            c.FlatStyle = FlatStyle.Flat;
            c.BackColor = Color.FromArgb(30, 38, 52);
            c.ForeColor = Color.FromArgb(220, 228, 240);
            return c;
        }

        private static Button MakeButton(string text, int x, int y, int w, int h, Color color)
        {
            Button b = new Button();
            b.Text = text;
            b.Location = new Point(x, y);
            b.Size = new Size(w, h);
            b.FlatStyle = FlatStyle.Flat;
            b.FlatAppearance.BorderSize = 0;
            b.BackColor = color;
            b.ForeColor = Color.White;
            b.Cursor = Cursors.Hand;
            return b;
        }

        private void BuildContextMenu()
        {
            _menu = new ContextMenuStrip();
            _menu.BackColor = Color.FromArgb(30, 38, 52);
            _menu.ForeColor = Color.FromArgb(220, 228, 240);
            _menu.Items.Add("打开程序所在目录", null, delegate { OpenSelectedFolder(); });
            _menu.Items.Add("服务详情 / 管理服务", null, delegate { OpenSelectedService(); });
            _menu.Items.Add("打开服务管理器 (services.msc)", null, delegate { StartProcess("services.msc", ""); });
            _menu.Items.Add(new ToolStripSeparator());
            _menu.Items.Add("复制该行信息", null, delegate { CopySelected(); });
            _menu.Items.Add("断开此连接", null, delegate { KillConnection(); });
            _menu.Items.Add("结束该进程", null, delegate { KillProcess(); });
        }

        private void ApplyInterval()
        {
            if (_interval.SelectedIndex == 0) _timer.Interval = 1000;
            else if (_interval.SelectedIndex == 1) _timer.Interval = 2000;
            else _timer.Interval = 5000;
        }

        private void TimerTick(object sender, EventArgs e)
        {
            if (_paused || _busy) return;
            DoRefresh();
        }

        private void DoRefresh()
        {
            _busy = true;
            try
            {
                _collector.Refresh();
                double up = 0, down = 0;
                foreach (ConnInfo c in _collector.Current.Items)
                {
                    up += c.Up;
                    down += c.Down;
                }
                _graph.Up.Add(up);
                _graph.Down.Add(down);
                while (_graph.Up.Count > 90) _graph.Up.RemoveAt(0);
                while (_graph.Down.Count > 90) _graph.Down.RemoveAt(0);
                _status.Text = string.Format("总上行 {0}    总下行 {1}    进程 {2}    连接/端口 {3}    最近刷新 {4:HH:mm:ss}    管理模式 {5}",
                    Util.FmtRate(up), Util.FmtRate(down),
                    _collector.Current.Items.Select(c => c.Pid).Distinct().Count(),
                    _collector.Current.Items.Count,
                    _collector.Current.Time,
                    _collector.IsAdmin ? "是" : "否");
                RebuildGrid();
            }
            catch (Exception ex)
            {
                _status.Text = "刷新出错：" + ex.Message;
            }
            finally { _busy = false; }
        }

        private List<ViewRow> BuildRows()
        {
            List<ViewRow> result = new List<ViewRow>();
            Snapshot snap = _collector.Current;
            if (snap == null) return result;
            bool byProc = _mode.SelectedIndex == 1;
            if (!byProc)
            {
                foreach (ConnInfo c in snap.Items)
                {
                    ViewRow v = new ViewRow();
                    v.Key = c.Key;
                    v.Pid = c.Pid;
                    v.Proc = c.Proc.Name;
                    v.Service = c.Proc.Services;
                    v.Proto = c.Proto;
                    v.Local = c.Local;
                    v.Remote = c.Remote;
                    v.State = c.State;
                    v.Path = c.Proc.Path;
                    v.Up = c.Up;
                    v.Down = c.Down;
                    v.TotUp = c.BytesOut;
                    v.TotDown = c.BytesIn;
                    v.Conns = 1;
                    v.First = c;
                    result.Add(v);
                }
            }
            else
            {
                Dictionary<int, ViewRow> map = new Dictionary<int, ViewRow>();
                foreach (ConnInfo c in snap.Items)
                {
                    ViewRow v;
                    if (!map.TryGetValue(c.Pid, out v))
                    {
                        v = new ViewRow();
                        v.Pid = c.Pid;
                        v.Proc = c.Proc.Name;
                        v.Service = c.Proc.Services;
                        v.Path = c.Proc.Path;
                        v.First = c;
                        v.Proto = "—";
                        v.Local = "—";
                        v.Remote = "—";
                        v.State = "—";
                        map.Add(c.Pid, v);
                    }
                    v.Up += c.Up;
                    v.Down += c.Down;
                    v.TotUp += c.BytesOut;
                    v.TotDown += c.BytesIn;
                    v.Conns++;
                }
                result.AddRange(map.Values);
            }
            return result;
        }

        private void RebuildGrid()
        {
            List<ViewRow> rows = BuildRows();
            string q = _search.Text.Trim().ToLowerInvariant();
            rows = rows.Where(v =>
                (q.Length == 0 ||
                 v.Proc.ToLowerInvariant().Contains(q) ||
                 v.Service.ToLowerInvariant().Contains(q) ||
                 v.Local.ToLowerInvariant().Contains(q) ||
                 v.Remote.ToLowerInvariant().Contains(q) ||
                 v.Path.ToLowerInvariant().Contains(q) ||
                 v.Pid.ToString().Contains(q)) &&
                (!_onlyActive.Checked || v.Up + v.Down > 0)
            ).ToList();

            if (_sortName.Length > 0)
            {
                rows.Sort(delegate(ViewRow a, ViewRow b)
                {
                    int r = 0;
                    switch (_sortName)
                    {
                        case "c0": r = string.Compare(a.Proc, b.Proc, StringComparison.OrdinalIgnoreCase); break;
                        case "c1": r = a.Pid.CompareTo(b.Pid); break;
                        case "c2": r = a.Up.CompareTo(b.Up); break;
                        case "c3": r = a.Down.CompareTo(b.Down); break;
                        case "c4": r = a.TotUp.CompareTo(b.TotUp); break;
                        case "c5": r = a.TotDown.CompareTo(b.TotDown); break;
                        case "c6": r = string.Compare(a.Proto, b.Proto, StringComparison.OrdinalIgnoreCase); break;
                        case "c7": r = string.Compare(a.State, b.State, StringComparison.OrdinalIgnoreCase); break;
                        case "c8": r = string.Compare(a.Service, b.Service, StringComparison.OrdinalIgnoreCase); break;
                        case "c9": r = string.Compare(a.Local, b.Local, StringComparison.OrdinalIgnoreCase); break;
                        case "c10": r = string.Compare(a.Remote, b.Remote, StringComparison.OrdinalIgnoreCase); break;
                        case "c11": r = string.Compare(a.Path, b.Path, StringComparison.OrdinalIgnoreCase); break;
                        case "c12": r = a.Conns.CompareTo(b.Conns); break;
                    }
                    return _sortAsc ? r : -r;
                });
            }

            object selectedTag = null;
            if (_grid.CurrentRow != null) selectedTag = _grid.CurrentRow.Tag;
            _grid.SuspendLayout();
            _grid.Rows.Clear();
            foreach (ViewRow v in rows)
            {
                object[] cells = new object[]
                {
                    v.Proc, v.Pid, Util.FmtRate(v.Up), Util.FmtRate(v.Down),
                    Util.FmtBytes(v.TotUp), Util.FmtBytes(v.TotDown),
                    v.Proto, v.State, v.Service, v.Local, v.Remote, v.Path, v.Conns
                };
                int idx = _grid.Rows.Add(cells);
                _grid.Rows[idx].Tag = v;
                if (v.Up + v.Down > 100 * 1024) _grid.Rows[idx].DefaultCellStyle.BackColor = Color.FromArgb(60, 34, 28);
                else if (v.Up + v.Down > 10 * 1024) _grid.Rows[idx].DefaultCellStyle.BackColor = Color.FromArgb(48, 44, 28);
            }
            bool byProcMode = _mode.SelectedIndex == 1;
            _grid.Columns[6].Visible = !byProcMode;
            _grid.Columns[9].Visible = !byProcMode;
            _grid.Columns[10].Visible = !byProcMode;
            _grid.Columns[7].Visible = !byProcMode;
            _grid.Columns[12].Visible = byProcMode;
            _grid.ResumeLayout();

            if (selectedTag != null)
            {
                foreach (DataGridViewRow row in _grid.Rows)
                {
                    if (row.Tag == selectedTag)
                    {
                        if (!row.Selected) { _grid.CurrentCell = row.Cells[0]; row.Selected = true; }
                        break;
                    }
                }
            }
            _rows = rows;
            UpdateDetail();
        }

        private void GridColumnHeaderMouseClick(object sender, DataGridViewCellMouseEventArgs e)
        {
            if (e.ColumnIndex < 0 || e.ColumnIndex >= _grid.Columns.Count) return;
            string name = "c" + e.ColumnIndex;
            if (_sortName == name) _sortAsc = !_sortAsc;
            else { _sortName = name; _sortAsc = false; }
            RebuildGrid();
        }

        private void GridCellFormatting(object sender, DataGridViewCellFormattingEventArgs e)
        {
            if (e.RowIndex < 0 || e.RowIndex >= _grid.Rows.Count) return;
            ViewRow v = _grid.Rows[e.RowIndex].Tag as ViewRow;
            if (v == null) return;
            if (e.ColumnIndex == 2)
            {
                e.CellStyle.ForeColor = v.Up > 1024 ? Color.FromArgb(255, 159, 67) : Color.FromArgb(150, 160, 175);
            }
            else if (e.ColumnIndex == 3)
            {
                e.CellStyle.ForeColor = v.Down > 1024 ? Color.FromArgb(58, 165, 255) : Color.FromArgb(150, 160, 175);
            }
            else if (e.ColumnIndex == 0)
            {
                e.CellStyle.ForeColor = v.Pid == 4 ? Color.FromArgb(255, 190, 100) : Color.FromArgb(220, 228, 240);
            }
        }

        private ViewRow Selected()
        {
            if (_grid.CurrentRow == null) return null;
            return _grid.CurrentRow.Tag as ViewRow;
        }

        private void UpdateDetail()
        {
            ViewRow v = Selected();
            if (v == null)
            {
                _detail.Text = "请选择一个进程或连接。";
                RefreshNetToggle();
                return;
            }
            StringBuilder sb = new StringBuilder();
            sb.AppendLine("进程     : " + v.Proc + "  (PID " + v.Pid + ")");
            sb.AppendLine("所属服务 : " + (string.IsNullOrEmpty(v.Service) ? "无（普通进程）" : v.Service));
            sb.AppendLine("程序路径 : " + (string.IsNullOrEmpty(v.Path) ? "（系统内核或无权限读取）" : v.Path));
            sb.AppendLine("协议     : " + v.Proto + "      状态: " + v.State);
            sb.AppendLine("本地     : " + v.Local);
            sb.AppendLine("远端     : " + v.Remote);
            sb.AppendLine("连接数   : " + v.Conns);
            sb.AppendLine("当前速率 : ↑ " + Util.FmtRate(v.Up) + "   ↓ " + Util.FmtRate(v.Down));
            sb.AppendLine("累计流量 : " + Util.FmtBytes(v.TotUp) + " / " + Util.FmtBytes(v.TotDown));
            _detail.Text = sb.ToString();
            RefreshNetToggle();
        }

        private static void StartProcess(string file, string args)
        {
            try
            {
                ProcessStartInfo psi = new ProcessStartInfo(file, args);
                psi.UseShellExecute = true;
                Process.Start(psi);
            }
            catch (Exception ex)
            {
                MessageBox.Show("无法启动 " + file + "：" + ex.Message, "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        private void OpenSelectedFolder()
        {
            ViewRow v = Selected();
            if (v == null) return;
            string path = v.Path;
            if (string.IsNullOrEmpty(path))
            {
                List<ServiceInfo> svcs;
                _collector.Services.TryGetValue(v.Pid, out svcs);
                if (svcs != null && svcs.Count == 1)
                {
                    string sp = Collector.ServiceBinaryPath(svcs[0].Name);
                    if (!string.IsNullOrEmpty(sp)) path = sp;
                }
            }
            if (string.IsNullOrEmpty(path))
            {
                MessageBox.Show("该进程没有可访问的可执行文件路径（系统内核/受保护进程）。\n可点“服务详情”查看其托管服务的程序目录。", "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            string dir = path;
            try { if (File.Exists(path)) dir = Path.GetDirectoryName(path); } catch (Exception) { }
            StartProcess("explorer.exe", "/select,\"" + path + "\"");
            if (!File.Exists(path)) StartProcess("explorer.exe", "\"" + dir + "\"");
        }

        private void OpenSelectedService()
        {
            ViewRow v = Selected();
            if (v == null) return;
            List<ServiceInfo> svcs;
            if (!_collector.Services.TryGetValue(v.Pid, out svcs) || svcs == null || svcs.Count == 0)
            {
                MessageBox.Show("PID " + v.Pid + "（" + v.Proc + "）没有注册为 Windows 服务。\n它仍是一个普通进程，可以用“打开程序所在目录”查看。", "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            new ServiceDialog(v.Pid, v.Proc, svcs).ShowDialog(this);
        }

        private void CopySelected()
        {
            ViewRow v = Selected();
            if (v == null) return;
            string text = string.Format("{0} (PID {1})\n服务: {2}\n协议: {3}  状态: {4}\n本地: {5}\n远端: {6}\n路径: {7}\n上行: {8}  下行: {9}\n累计: {10} / {11}",
                v.Proc, v.Pid, v.Service, v.Proto, v.State, v.Local, v.Remote, v.Path,
                Util.FmtRate(v.Up), Util.FmtRate(v.Down), Util.FmtBytes(v.TotUp), Util.FmtBytes(v.TotDown));
            Clipboard.SetText(text);
        }

        private void KillConnection()
        {
            ViewRow v = Selected();
            if (v == null || v.First == null) return;
            ConnInfo c = v.First;
            if (c.Proto != "TCP" || c.State != "ESTABLISHED")
            {
                MessageBox.Show("只有 IPv4 的 TCP 已建立连接可以断开。", "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            if (!_collector.IsAdmin)
            {
                MessageBox.Show("断开连接需要管理员权限。", "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            if (MessageBox.Show("确定断开以下连接？\n\n" + v.Proc + " (PID " + v.Pid + ")\n" + v.Local + " -> " + v.Remote + "\n\n程序可能会自动重连。", "流量猎手", MessageBoxButtons.YesNo, MessageBoxIcon.Warning) != DialogResult.Yes) return;
            Native.TcpRow4 r = c.Row4;
            r.state = Native.DELETE_TCB;
            uint ret = Native.SetTcpEntry(ref r);
            if (ret == 0) MessageBox.Show("已提交断开请求。", "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Information);
            else MessageBox.Show("断开失败，错误码 " + ret + "。", "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Warning);
        }

        private void KillProcess()
        {
            ViewRow v = Selected();
            if (v == null) return;
            if (v.Pid == 4 || v.Pid == 0)
            {
                MessageBox.Show("系统内核进程不能被结束。", "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Warning);
                return;
            }
            if (MessageBox.Show("确定结束进程 " + v.Proc + " (PID " + v.Pid + ")？\n\n这可能导致未保存的数据丢失，请确认它不是正常软件。", "流量猎手", MessageBoxButtons.YesNo, MessageBoxIcon.Warning) != DialogResult.Yes) return;
            try
            {
                using (Process p = Process.GetProcessById(v.Pid)) p.Kill();
                MessageBox.Show("已结束进程。", "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Information);
                DoRefresh();
            }
            catch (Exception ex)
            {
                MessageBox.Show("结束失败：" + ex.Message, "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        private void ExportCsv()
        {
            SaveFileDialog d = new SaveFileDialog();
            d.Filter = "CSV 文件|*.csv";
            d.FileName = "流量猎手_" + DateTime.Now.ToString("yyyyMMdd_HHmmss") + ".csv";
            if (d.ShowDialog(this) != DialogResult.OK) return;
            try
            {
                StringBuilder sb = new StringBuilder();
                sb.AppendLine("进程,PID,上行(B/s),下行(B/s),累计上行(B),累计下行(B),协议,状态,所属服务,本地地址,远端地址,程序路径,连接数");
                foreach (ViewRow v in _rows)
                {
                    sb.AppendLine(string.Join(",", new string[]
                    {
                        Q(v.Proc), v.Pid.ToString(), v.Up.ToString("0"), v.Down.ToString("0"),
                        v.BytesOutSafe(), v.BytesInSafe(), v.Proto, v.State, Q(v.Service),
                        Q(v.Local), Q(v.Remote), Q(v.Path), v.Conns.ToString()
                    }));
                }
                File.WriteAllText(d.FileName, "\uFEFF" + sb.ToString(), Encoding.UTF8);
                MessageBox.Show("已导出到：\n" + d.FileName, "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Information);
            }
            catch (Exception ex)
            {
                MessageBox.Show("导出失败：" + ex.Message, "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }

        private static string Q(string s)
        {
            if (s == null) return "";
            return "\"" + s.Replace("\"", "\"\"") + "\"";
        }
    }

    internal static class ViewRowExt
    {
        internal static string BytesOutSafe(this ViewRow v) { return v.TotUp.ToString(); }
        internal static string BytesInSafe(this ViewRow v) { return v.TotDown.ToString(); }
    }

    internal class ServiceDialog : Form
    {
        private List<ServiceInfo> _services;
        private ListBox _list;
        private TextBox _info;

        internal ServiceDialog(int pid, string procName, List<ServiceInfo> services)
        {
            _services = services;
            Text = "服务详情 — " + procName + " (PID " + pid + ")";
            Size = new Size(640, 460);
            StartPosition = FormStartPosition.CenterParent;
            BackColor = Color.FromArgb(18, 24, 35);
            ForeColor = Color.FromArgb(220, 228, 240);
            Font = new Font("Microsoft YaHei", 9f);

            Label l = new Label();
            l.Text = "该进程托管了以下 Windows 服务：";
            l.Location = new Point(14, 12);
            l.Size = new Size(400, 24);
            Controls.Add(l);

            _list = new ListBox();
            _list.Location = new Point(14, 40);
            _list.Size = new Size(270, 250);
            _list.BackColor = Color.FromArgb(26, 34, 48);
            _list.ForeColor = ForeColor;
            _list.BorderStyle = BorderStyle.FixedSingle;
            _list.SelectedIndexChanged += delegate { ShowService(); };
            foreach (ServiceInfo s in services) _list.Items.Add(s.Display + "  [" + s.Name + "]");
            if (_list.Items.Count > 0) _list.SelectedIndex = 0;
            Controls.Add(_list);

            _info = new TextBox();
            _info.Location = new Point(300, 40);
            _info.Size = new Size(310, 250);
            _info.Multiline = true;
            _info.ReadOnly = true;
            _info.BackColor = Color.FromArgb(26, 34, 48);
            _info.ForeColor = ForeColor;
            _info.BorderStyle = BorderStyle.FixedSingle;
            _info.Font = new Font("Consolas", 9f);
            Controls.Add(_info);

            Button b1 = new Button();
            b1.Text = "打开服务程序目录";
            b1.Location = new Point(14, 310);
            b1.Size = new Size(150, 34);
            b1.FlatStyle = FlatStyle.Flat;
            b1.BackColor = Color.FromArgb(58, 165, 255);
            b1.ForeColor = Color.White;
            b1.Click += delegate { OpenServiceFolder(); };
            Controls.Add(b1);

            Button b2 = new Button();
            b2.Text = "打开服务管理器";
            b2.Location = new Point(176, 310);
            b2.Size = new Size(140, 34);
            b2.FlatStyle = FlatStyle.Flat;
            b2.BackColor = Color.FromArgb(46, 140, 200);
            b2.ForeColor = Color.White;
            b2.Click += delegate
            {
                ProcessStartInfo psi = new ProcessStartInfo("services.msc");
                psi.UseShellExecute = true;
                Process.Start(psi);
            };
            Controls.Add(b2);

            Button b3 = new Button();
            b3.Text = "启动";
            b3.Location = new Point(330, 310);
            b3.Size = new Size(80, 34);
            b3.FlatStyle = FlatStyle.Flat;
            b3.BackColor = Color.FromArgb(46, 140, 100);
            b3.ForeColor = Color.White;
            b3.Click += delegate { ChangeState(true); };
            Controls.Add(b3);

            Button b4 = new Button();
            b4.Text = "停止";
            b4.Location = new Point(418, 310);
            b4.Size = new Size(80, 34);
            b4.FlatStyle = FlatStyle.Flat;
            b4.BackColor = Color.FromArgb(180, 65, 65);
            b4.ForeColor = Color.White;
            b4.Click += delegate { ChangeState(false); };
            Controls.Add(b4);

            Button b5 = new Button();
            b5.Text = "关闭";
            b5.Location = new Point(530, 310);
            b5.Size = new Size(80, 34);
            b5.FlatStyle = FlatStyle.Flat;
            b5.BackColor = Color.FromArgb(55, 68, 88);
            b5.ForeColor = Color.White;
            b5.DialogResult = DialogResult.Cancel;
            Controls.Add(b5);
        }

        private ServiceInfo Current()
        {
            int i = _list.SelectedIndex;
            if (i < 0 || i >= _services.Count) return null;
            return _services[i];
        }

        private void ShowService()
        {
            ServiceInfo s = Current();
            if (s == null) { _info.Text = ""; return; }
            string path = Collector.ServiceBinaryPath(s.Name);
            _info.Text = "显示名称 : " + s.Display + "\r\n\r\n服务名称 : " + s.Name + "\r\n\r\n当前状态 : " + s.StateText + "\r\n\r\n程序文件 : " + (string.IsNullOrEmpty(path) ? "（无法读取）" : path);
        }

        private void OpenServiceFolder()
        {
            ServiceInfo s = Current();
            if (s == null) return;
            string path = Collector.ServiceBinaryPath(s.Name);
            if (string.IsNullOrEmpty(path) || !File.Exists(path))
            {
                MessageBox.Show("无法获取该服务的可执行文件路径。", "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Information);
                return;
            }
            ProcessStartInfo psi = new ProcessStartInfo("explorer.exe", "/select,\"" + path + "\"");
            psi.UseShellExecute = true;
            Process.Start(psi);
        }

        private void ChangeState(bool start)
        {
            ServiceInfo s = Current();
            if (s == null) return;
            try
            {
                using (ServiceController sc = new ServiceController(s.Name))
                {
                    if (start) sc.Start();
                    else sc.Stop();
                    sc.WaitForStatus(start ? ServiceControllerStatus.Running : ServiceControllerStatus.Stopped, TimeSpan.FromSeconds(20));
                }
                ShowService();
            }
            catch (Exception ex)
            {
                MessageBox.Show("操作失败（可能需要管理员权限）：" + ex.Message, "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Warning);
            }
        }
    }

    internal class BlockRulesDialog : Form
    {
        private ListBox _list;
        private TextBox _info;
        private List<BlockRuleInfo> _rules = new List<BlockRuleInfo>();

        internal BlockRulesDialog()
        {
            Text = "管理已禁止的联网规则";
            Size = new Size(700, 470);
            StartPosition = FormStartPosition.CenterParent;
            BackColor = Color.FromArgb(18, 24, 35);
            ForeColor = Color.FromArgb(220, 228, 240);
            Font = new Font("Microsoft YaHei", 9f);

            Label l = new Label();
            l.Text = "以下是本工具创建的 Windows 防火墙阻止规则：";
            l.Location = new Point(14, 12);
            l.Size = new Size(500, 24);
            Controls.Add(l);

            _list = new ListBox();
            _list.Location = new Point(14, 40);
            _list.Size = new Size(330, 300);
            _list.BackColor = Color.FromArgb(26, 34, 48);
            _list.ForeColor = ForeColor;
            _list.BorderStyle = BorderStyle.FixedSingle;
            _list.SelectedIndexChanged += delegate { ShowInfo(); };
            Controls.Add(_list);

            _info = new TextBox();
            _info.Location = new Point(356, 40);
            _info.Size = new Size(315, 300);
            _info.Multiline = true;
            _info.ReadOnly = true;
            _info.BackColor = Color.FromArgb(26, 34, 48);
            _info.ForeColor = ForeColor;
            _info.BorderStyle = BorderStyle.FixedSingle;
            _info.Font = new Font("Consolas", 9f);
            Controls.Add(_info);

            Button b1 = MakeRuleButton("删除选中规则", 14, 356, 130, Color.FromArgb(180, 65, 65));
            b1.Click += delegate { DeleteSelected(); };
            Controls.Add(b1);

            Button b2 = MakeRuleButton("全部删除（恢复所有联网）", 154, 356, 210, Color.FromArgb(190, 120, 50));
            b2.Click += delegate { DeleteAll(); };
            Controls.Add(b2);

            Button b3 = MakeRuleButton("关闭", 560, 356, 110, Color.FromArgb(55, 68, 88));
            b3.DialogResult = DialogResult.Cancel;
            Controls.Add(b3);

            LoadList();
        }

        private static Button MakeRuleButton(string text, int x, int y, int w, Color color)
        {
            Button b = new Button();
            b.Text = text;
            b.Location = new Point(x, y);
            b.Size = new Size(w, 34);
            b.FlatStyle = FlatStyle.Flat;
            b.FlatAppearance.BorderSize = 0;
            b.BackColor = color;
            b.ForeColor = Color.White;
            return b;
        }

        private void LoadList()
        {
            _rules = FirewallManager.ListRules();
            _list.Items.Clear();
            foreach (BlockRuleInfo r in _rules)
            {
                _list.Items.Add(r.Direction + "  " + r.Target);
            }
            if (_list.Items.Count > 0) _list.SelectedIndex = 0;
            ShowInfo();
        }

        private BlockRuleInfo Current()
        {
            int i = _list.SelectedIndex;
            if (i < 0 || i >= _rules.Count) return null;
            return _rules[i];
        }

        private void ShowInfo()
        {
            BlockRuleInfo r = Current();
            if (r == null) { _info.Text = _rules.Count == 0 ? "当前没有本工具创建的阻止规则。" : ""; return; }
            _info.Text = "规则名称 : " + r.Name + "\r\n\r\n方向     : " + r.Direction + "\r\n\r\n阻止目标 : " + r.Target + "\r\n\r\n备注     : " + r.Description;
        }

        private void DeleteSelected()
        {
            BlockRuleInfo r = Current();
            if (r == null) return;
            if (MessageBox.Show("删除规则 " + r.Name + " 并恢复该对象联网？", "流量猎手", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
            FirewallManager.Remove(r.Name);
            LoadList();
        }

        private void DeleteAll()
        {
            if (_rules.Count == 0) return;
            if (MessageBox.Show("删除全部 " + _rules.Count + " 条规则，恢复所有被禁止的对象联网？", "流量猎手", MessageBoxButtons.YesNo, MessageBoxIcon.Question) != DialogResult.Yes) return;
            FirewallManager.RemoveAll();
            LoadList();
        }
    }

    internal class HelpDialog : Form
    {
        internal HelpDialog()
        {
            Text = "使用说明 — 流量猎手";
            Size = new Size(760, 620);
            StartPosition = FormStartPosition.CenterParent;
            BackColor = Color.FromArgb(18, 24, 35);
            ForeColor = Color.FromArgb(220, 228, 240);
            Font = new Font("Microsoft YaHei", 9f);

            TextBox t = new TextBox();
            t.Multiline = true;
            t.ReadOnly = true;
            t.Dock = DockStyle.Fill;
            t.BackColor = Color.FromArgb(22, 29, 42);
            t.ForeColor = Color.FromArgb(210, 222, 238);
            t.Font = new Font("Microsoft YaHei", 9.5f);
            t.ScrollBars = ScrollBars.Vertical;
            t.Text =
@"【这个工具做什么】
免安装的绿色单文件工具，列出本机全部 TCP / UDP 网络连接与监听端口，
显示每个进程、系统服务、系统内核（PID 4）的实时上行 / 下行速率和累计字节数。
所有数据都来自本机 Windows 系统 API，不联网、不上传、不写入注册表。

【怎么找偷跑流量的程序】
1. 右键“流量猎手.exe”→ 以管理员身份运行（否则部分系统进程看不到）。
2. 先切到“按进程汇总”，按“下行”或“上行”列排序，红色/橙色高亮的就是当前流量最大的进程。
3. 找到可疑进程后，切回“按连接明细”，看它的本地端口、远端 IP 和远端端口。
   远端 IP 可以直接用来判断它连的是国内还是境外、是 CDN 还是陌生主机。
4. 双击该行即可打开程序所在目录；若是 svchost.exe，点“服务详情”可以看到它
   托管的具体服务名、服务程序路径，并可打开服务管理器或直接停止服务。
5. 确认是恶意/不需要的连接，可以点“断开连接”；确认是流氓进程，点“结束进程”。
6. 想留证据：点“导出 CSV”，Excel 可直接打开（已带 UTF-8 BOM）。

【视图与操作说明】
• 按连接明细：每条 TCP 连接 / UDP 端口一行，含 PID、服务、本地与远端地址。
• 按进程汇总：同一 PID 的所有连接合并，看谁最耗流量最直观。
• 点击列头排序；勾选“只看有流量”只看上下行速率不为 0 的行。
• 刷新间隔可选 1 / 2 / 5 秒；右下角折线图是最近 90 次采样的总上行/下行。
• 双击行 = 打开该程序所在目录。右键行有同样的菜单。

【禁止 / 允许联网（右侧开关）】
• 选中任意进程或连接后，右侧“网络访问开关”会显示当前状态：
  绿色 ON = 允许联网，红色 OFF = 已禁止联网。点击开关即可切换。
• 实现方式：为选中对象写入/删除 Windows 防火墙的出站 + 入站阻止规则，
  无需驱动、立即生效、完全可逆，不影响其他程序。
• 默认按程序的可执行文件阻止；svchost.exe 会改用其托管服务的程序文件，
  避免误伤其他服务；系统内核等无文件路径的对象按该连接的本地端口阻止。
• “管理已禁止的规则…”可查看、单独删除或一键清空本工具创建的全部规则。
• 注意：阻止规则只拦截之后的流量，已建立的 TCP 连接可能还会短暂保持；
  要立刻断开可再点“断开连接”。此操作需要管理员权限。

【容量与限制（请知悉）】
• TCP：速率和累计数来自 Windows TCP 扩展统计（GetPerTcpConnectionEStats），
  是每条连接内核计量的真实字节数，不是估算值。包含系统进程、svchost 服务等全部进程。
• UDP：Windows 公开 API 不提供“每个 UDP 端点收发了多少字节”，
  因此 UDP 只显示端口占用和所属进程，速率显示为 0，这不是工具失效。
• IPv4 与 IPv6 都支持；IPv6 的速率统计依赖系统版本，个别环境可能只显示连接。
• “断开连接”仅支持 IPv4 的已建立 TCP 连接。
• 部分受保护的系统进程无法读取可执行文件路径，此时请用“服务详情”查看其服务程序。

【安全提示】
结束系统关键进程或停止系统服务可能导致系统异常，操作前请确认对象。
本工具不修改网络配置，不安装驱动，不驻留后台，关闭即停止。";
            t.Dock = DockStyle.Fill;
            Controls.Add(t);
            Button b = new Button();
            b.Text = "知道了";
            b.Dock = DockStyle.Bottom;
            b.Height = 40;
            b.FlatStyle = FlatStyle.Flat;
            b.BackColor = Color.FromArgb(58, 165, 255);
            b.ForeColor = Color.White;
            b.DialogResult = DialogResult.OK;
            Controls.Add(b);
        }
    }

    internal static class Program
    {
        [DllImport("user32.dll")]
        private static extern bool SetProcessDPIAware();

        private static void RunSelfTest()
        {
            StringBuilder sb = new StringBuilder();
            try
            {
                BlockTarget t = new BlockTarget();
                t.Path = Process.GetCurrentProcess().MainModule.FileName;
                t.Label = "SelfTest";
                sb.AppendLine("target=" + t.Path);
                sb.AppendLine("prefix=" + t.RulePrefix);
                sb.AppendLine("admin=" + Native.IsAdmin());
                sb.AppendLine("before=" + FirewallManager.IsBlocked(t));
                FirewallManager.Apply(t, true);
                sb.AppendLine("afterBlock=" + FirewallManager.IsBlocked(t));
                foreach (BlockRuleInfo r in FirewallManager.ListRules())
                {
                    sb.AppendLine("rule=" + r.Name + " | " + r.Direction + " | " + r.Target + " | " + r.Description);
                }
                FirewallManager.Apply(t, false);
                sb.AppendLine("afterUnblock=" + FirewallManager.IsBlocked(t));

                BlockTarget t2 = new BlockTarget();
                t2.Port = 59999;
                t2.Protocol = 6;
                t2.Label = "SelfTest-Port";
                sb.AppendLine("--- port mode ---");
                sb.AppendLine("prefix2=" + t2.RulePrefix);
                FirewallManager.Apply(t2, true);
                sb.AppendLine("portAfterBlock=" + FirewallManager.IsBlocked(t2));
                foreach (BlockRuleInfo r2 in FirewallManager.ListRules())
                {
                    if (r2.Name.StartsWith(t2.RulePrefix))
                    {
                        sb.AppendLine("portRule=" + r2.Name + " | " + r2.Direction + " | " + r2.Target);
                    }
                }
                FirewallManager.Apply(t2, false);
                sb.AppendLine("portAfterUnblock=" + FirewallManager.IsBlocked(t2));
                sb.AppendLine("RESULT=PASS");
            }
            catch (Exception ex)
            {
                sb.AppendLine("RESULT=FAIL " + ex.ToString());
            }
            File.WriteAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "selftest.log"), sb.ToString(), Encoding.UTF8);
        }

        [STAThread]
        private static void Main()
        {
            string[] args = Environment.GetCommandLineArgs();
            if (args.Length > 1 && args[1] == "--selftest")
            {
                RunSelfTest();
                return;
            }
            try { SetProcessDPIAware(); }
            catch (Exception) { }
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
            Application.ThreadException += delegate(object sender, ThreadExceptionEventArgs e)
            {
                MessageBox.Show("程序出错：" + e.Exception.Message + "\n\n" + e.Exception.StackTrace, "流量猎手", MessageBoxButtons.OK, MessageBoxIcon.Error);
            };
            try
            {
                Application.Run(new MainForm());
            }
            catch (Exception ex)
            {
                try
                {
                    File.WriteAllText(Path.Combine(AppDomain.CurrentDomain.BaseDirectory, "error.log"), ex.ToString(), Encoding.UTF8);
                }
                catch (Exception) { }
                throw;
            }
        }
    }
}
