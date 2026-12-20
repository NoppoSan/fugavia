using System;
using System.IO;
using System.Text;
using System.Collections;
using System.Collections.Generic;
using System.Linq;
using System.Diagnostics;
using System.Globalization;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows;
using System.Windows.Threading;
using System.Windows.Markup;
using System.Runtime.InteropServices;
using System.Reflection;
namespace Fugavia {
public sealed class L: List<object> {
    public L(params object[] items){ AddRange(items); }
    public double N(int i){return Convert.ToDouble(this[i],CultureInfo.InvariantCulture);}
    public int I(int i){return (int)N(i);}
    public string S(int i){return Convert.ToString(this[i],CultureInfo.InvariantCulture);}
    public O D(int i){return (O)this[i];}
    public IEnumerable<L> Lines {get{return this.Cast<L>();}}
    public IEnumerable<O> Rows {get{return this.Cast<O>();}}
}
public sealed class O: Dictionary<string,object> {
    public O(params object[] kv){for(int i=0;i<kv.Length;i+=2)this[(string)kv[i]]=kv[i+1];}
    public object V(string k){object v;return TryGetValue(k,out v)?v:null;}
    public string S(string k,string def=""){return V(k)==null?def:Convert.ToString(this[k],CultureInfo.InvariantCulture);}
    public double N(string k,double def=0){return V(k)==null?def:Convert.ToDouble(this[k],CultureInfo.InvariantCulture);}
    public int I(string k,int def=0){return (int)N(k,def);}
    public bool B(string k){return V(k) is bool && (bool)this[k];}
    public O D(string k){return V(k) as O??new O();}
    public L A(string k){return V(k) as L??new L();}
    public L Ensure(string k){if(!(V(k) is L))this[k]=new L();return (L)this[k];}
    public O Sub(string k){if(!(V(k) is O))this[k]=new O();return (O)this[k];}
    public O Copy(){return (O)Json.Clone(this);}
}
static class Json {
    static JavaScriptSerializer J(){return new JavaScriptSerializer{MaxJsonLength=135000000,RecursionLimit=100};}
    public static string Print(object v){return J().Serialize(v);}
    public static O Parse(string text){return (O)Clone(J().DeserializeObject(text));}
    public static object Clone(object src){
        var d=src as IDictionary<string,object>;
        if(d!=null){O o=new O();foreach(var pair in d)o[pair.Key]=Clone(pair.Value);return o;}
        var a=src as IList;
        if(a!=null){L l=new L();l.Capacity=a.Count;foreach(object x in a)l.Add(Clone(x));return l;}
        return src;
    }
    public static string Pretty(object x){
        string s=Print(x);StringBuilder b=new StringBuilder();bool quoted=false,escaped=false;int depth=0;
        foreach(char c in s){
            if(!escaped && c=='"')quoted=!quoted;
            if(quoted){b.Append(c);escaped=c=='\\'&&!escaped;continue;}
            escaped=false;
            if(c=='{'||c=='['){b.Append(c).AppendLine().Append(' ',++depth*2);}
            else if(c=='}'||c==']'){b.AppendLine().Append(' ',--depth*2).Append(c);}
            else if(c==',')b.Append(c).AppendLine().Append(' ',depth*2);
            else if(c==':')b.Append(": ");
            else b.Append(c);
        }
        return b.ToString();
    }
}
sealed class Bridge:IDisposable {
    readonly Process proc=new Process();
    readonly Dictionary<int,TaskCompletionSource<object>> pending=new Dictionary<int,TaskCompletionSource<object>>();
    readonly object writeGate=new object();
    readonly StringBuilder diagnostic=new StringBuilder();
    readonly Dispatcher dispatcher=Dispatcher.CurrentDispatcher;
    int seq;
    volatile bool closed;
    public Action<O> Push;
    public static string Root=AppDomain.CurrentDomain.BaseDirectory;
    public static string FileAt(string relative){return Path.Combine(Root,relative);}
    static string Interpreter(){
        string file=FileAt("runtime.local.json");
        if(!File.Exists(file))throw new FileNotFoundException("README の手順で Python とライブラリを用意し、runtime.example.json を runtime.local.json にコピーしてください。");
        string path;
        try{
            path=Json.Parse(File.ReadAllText(file,Encoding.UTF8)).S("python");
            if(!String.IsNullOrWhiteSpace(path))path=Path.GetFullPath(FileAt(path));
        }catch(Exception e){throw new InvalidDataException("runtime.local.json を読み取れません。runtime.example.json と書式を比べてください。",e);}
        if(!File.Exists(path))throw new FileNotFoundException("Python 3.12 x64 が見つかりません。README の導入手順と runtime.local.json の python を確認してください。");
        return path;
    }
    public Bridge(){
        proc.StartInfo=new ProcessStartInfo(Interpreter(),"-E -B -s -X utf8 -u desktop\\bridge.py"){
            WorkingDirectory=Root,UseShellExecute=false,CreateNoWindow=true,
            RedirectStandardInput=true,RedirectStandardOutput=true,RedirectStandardError=true,
            StandardOutputEncoding=new UTF8Encoding(false),StandardErrorEncoding=new UTF8Encoding(false)
        };
        proc.ErrorDataReceived+=(s,a)=>{if(a.Data!=null)lock(diagnostic){diagnostic.AppendLine(a.Data);if(diagnostic.Length>4000)diagnostic.Remove(0,diagnostic.Length-4000);}};
        proc.Start();proc.BeginErrorReadLine();
        var t=new Thread(Read){IsBackground=true,Name="Fugavia engine events"};t.Start();
    }
    void Read(){
        string error="音声エンジンとの接続が終了しました。";
        try{
            string line;
            while((line=proc.StandardOutput.ReadLine())!=null){
                var o=Json.Parse(line);
                if(o.ContainsKey("event")){var ev=o;dispatcher.BeginInvoke(new Action(()=>{if(Push!=null&&!closed)Push(ev);}));continue;}
                TaskCompletionSource<object> cb;
                lock(pending){if(!pending.TryGetValue(o.I("n"),out cb))continue;pending.Remove(o.I("n"));}
                if(o.ContainsKey("error"))cb.TrySetException(new Exception(o.S("error")));
                else cb.TrySetResult(o.V("result"));
            }
        }catch(Exception ex){error=ex.Message;}
        lock(diagnostic){error+="\n"+diagnostic.ToString();}
        lock(pending){closed=true;foreach(var t in pending.Values)t.TrySetException(new Exception(error));pending.Clear();}
    }
    void Write(object req){
        var bytes=Encoding.UTF8.GetBytes(Json.Print(req)+"\n");
        lock(writeGate){var st=proc.StandardInput.BaseStream;st.Write(bytes,0,bytes.Length);st.Flush();}
    }
    // Serialize on a single writer so Stop cannot overtake Play.
    Task writer=Task.FromResult(0);
    public Task<object> Send(string op,O args=null){
        var cb=new TaskCompletionSource<object>();int n=Interlocked.Increment(ref seq);
        lock(pending){
            if(closed)throw new Exception("音声エンジンを再起動してください。");
            pending[n]=cb;
            writer=writer.ContinueWith(_=>{
                try{Write(new O("n",n,"cmd",op,"args",args??new O()));}
                catch(Exception e){lock(pending)pending.Remove(n);cb.TrySetException(e);}
            },TaskScheduler.Default);
        }
        return cb.Task;
    }
    public async Task<O> Ask(string op,O args=null){return (O)await Send(op,args);}
    public void Dispose(){
        try{if(!proc.HasExited){Write(new O("cmd","quit"));proc.StandardInput.Close();if(!proc.WaitForExit(2200))proc.Kill();}}catch{}
        closed=true;proc.Dispose();
    }
}
sealed class Tempo {
    readonly List<double> beats=new List<double>(),secs=new List<double>(),rates=new List<double>();
    public double Bar;
    public double End;
    public Tempo(O doc){
        L met=doc.A("meter");Bar=met.N(0)*4/met.N(1);
        foreach(L c in doc.A("tempo").Lines){
            double b=c.N(0),s=beats.Count==0?0:Sec(b);beats.Add(b);secs.Add(s);rates.Add(60/c.N(1));
        }
        if(doc.N("scoreEnd")>0)End=Beat(Sec(0)+doc.N("scoreEnd"));
        foreach(O t in doc.A("tracks").Rows){
            foreach(L n in t.A("notes").Lines)End=Math.Max(End,n.N(0)+n.N(1));
            foreach(O c in t.A("clips").Rows)End=Math.Max(End,Beat(Sec(c.N("at"))+c.N("len")));
        }
    }
    static int Index(List<double> a,double n){int i=a.BinarySearch(n);return i>=0?i:Math.Max(0,~i-1);}
    public double Sec(double b){int i=Index(beats,b);return secs[i]+(b-beats[i])*rates[i];}
    public double Beat(double s){int i=Index(secs,s);return beats[i]+(s-secs[i])/rates[i];}
    public double Bpm(double b){return 60/rates[Index(beats,b)];}
}
static class Program {
    public static string Test="",OpenPath="";
    internal static bool FileMcp;
    internal static string SongArgument(string[] args){
        if(args.Length!=1||!args[0].EndsWith(".fuga",StringComparison.OrdinalIgnoreCase))return "";
        try{return Path.GetFullPath(args[0]);}
        catch(Exception){return "";}
    }
    public static bool Checking{get{return Test!="";}}
    [DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr handle);
    [DllImport("user32.dll")] static extern bool IsIconic(IntPtr handle);
    [DllImport("user32.dll")] static extern bool ShowWindowAsync(IntPtr handle,int command);
    [STAThread] public static int Main(string[] args){
        if(args.Length==1&&args[0]=="--mcp")return McpPipe.Relay();
        if(args.Length==2&&args[0]=="--mcp")return McpPipe.SelectChannel(args[1])?McpPipe.Relay():2;
        if(args.Length>0&&args[0]=="--mcp-file"){
            if(args.Length!=2&&(args.Length!=4||args[2]!="--draft"))return 2;
            var input=SongArgument(new[]{args[1]});
            if(input==""||!File.Exists(input))return 2;
            if(args.Length==4&&!Studio.ConfigureReview(new[]{"--mcp-window","default",input,args[2],args[3]}))return 2;
            FileMcp=true;args=new[]{input};
        }
        if(args.Length>=3&&args[0]=="--mcp-window"){
            if(!Studio.ConfigureReview(args))return 2;
            args=new[]{args[2]};
        }
        if(args.Length>0 && (args[0]=="--check"||args[0]=="--self-test"))Test=args[0];
        OpenPath=SongArgument(args);
        if(!Checking&&args.Length!=0&&OpenPath==""&&args[0]!="--close")return 2;
        bool stopRequested=args.Length==1&&args[0]=="--close";
        bool created;using(var gate=new Mutex(true,"Local\\FugaviaStudio_"+(Checking?"QA":"UI"),out created)){
        if((!created&&(Checking||args.Length==0))||stopRequested){
            if(created)return 0;
            string self=Process.GetCurrentProcess().MainModule.FileName;
            foreach(Process p in Process.GetProcessesByName("Fugavia")){
                try{
                    if(p.Id==Process.GetCurrentProcess().Id||p.MainWindowHandle==IntPtr.Zero||!String.Equals(self,p.MainModule.FileName,StringComparison.OrdinalIgnoreCase))continue;
                    if(stopRequested)p.CloseMainWindow();
                    else if(!Checking){
                        if(IsIconic(p.MainWindowHandle))ShowWindowAsync(p.MainWindowHandle,9);
                        SetForegroundWindow(p.MainWindowHandle);
                    }

                    break;
                }catch(System.ComponentModel.Win32Exception){}catch(InvalidOperationException){}
            }
            return 0;
        }
        try{
            Directory.SetCurrentDirectory(Bridge.Root);var app=new Application();
            app.Resources=(ResourceDictionary)XamlReader.Load(Assembly.GetExecutingAssembly().GetManifestResourceStream("Skin.xaml"));
            var view=new Studio();
            if(FileMcp){
                app.ShutdownMode=ShutdownMode.OnExplicitShutdown;
                app.DispatcherUnhandledException+=(s,e)=>{e.Handled=true;app.Shutdown(1);};
                app.Startup+=async delegate{app.Shutdown(await view.FileSession());};
                return app.Run();
            }
            app.DispatcherUnhandledException+=(s,e)=>{e.Handled=true;view.Error(e.Exception);};
            return app.Run(view);
        }catch(Exception ex){if(FileMcp)return 1;if(Checking)File.WriteAllText(Bridge.FileAt("support\\desktop-test.log"),ex.ToString());else MessageBox.Show(ex.Message,"Fugavia",MessageBoxButton.OK,MessageBoxImage.Error);return 1;}
        }
    }



}
}
