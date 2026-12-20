using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Linq;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Win32.SafeHandles;

namespace Fugavia {
sealed class McpPipe : IDisposable {
    static readonly Encoding Utf8=new UTF8Encoding(false,true);
    static readonly SecurityIdentifier User=WindowsIdentity.GetCurrent().User;
    static string DirectoryPath(){
        using(var sha=SHA256.Create()){
            var key=sha.ComputeHash(Utf8.GetBytes(AppDomain.CurrentDomain.BaseDirectory.ToUpperInvariant()));
            return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                "Fugavia-MCP-"+BitConverter.ToString(key,0,12).Replace("-","")+(channel==""?"":"-"+channel));
        }
    }
    static string channel="";
    internal static string Suffix{get{return channel==""?"":" "+channel;}}
    internal static bool SelectChannel(string value){
        if(!System.Text.RegularExpressions.Regex.IsMatch(value,@"\A[A-Za-z0-9_-]{1,40}\z"))return false;
        channel=value=="default"?"":value;
        return true;
    }
    internal static string Address{get{return Path.Combine(DirectoryPath(),"active");}}
    static void CheckOwner(FileSystemInfo item,FileSystemSecurity security){
        if((item.Attributes&FileAttributes.ReparsePoint)!=0||!User.Equals(security.GetOwner(typeof(SecurityIdentifier))))
            throw new UnauthorizedAccessException();
        foreach(FileSystemAccessRule r in security.GetAccessRules(true,true,typeof(SecurityIdentifier)))
            if(r.AccessControlType==AccessControlType.Allow&&!User.Equals(r.IdentityReference))
                throw new UnauthorizedAccessException();
    }
    static FileStream Publish(string name,string key){
        var acl=new DirectorySecurity();
        acl.SetAccessRuleProtection(true,false);
        acl.SetOwner(User);
        acl.AddAccessRule(new FileSystemAccessRule(User,FileSystemRights.FullControl,
            InheritanceFlags.ContainerInherit|InheritanceFlags.ObjectInherit,PropagationFlags.None,AccessControlType.Allow));
        var dir=Directory.CreateDirectory(DirectoryPath(),acl);
        CheckOwner(dir,dir.GetAccessControl());
        // The open handle is the lifetime of the rendezvous file, including process failure.
        var fileAcl=new FileSecurity();
        fileAcl.SetAccessRuleProtection(true,false);
        fileAcl.SetOwner(User);
        fileAcl.AddAccessRule(new FileSystemAccessRule(User,FileSystemRights.FullControl,AccessControlType.Allow));
        var file=new FileStream(Address,FileMode.CreateNew,FileSystemRights.FullControl,
                                FileShare.Read|FileShare.Delete,4096,FileOptions.DeleteOnClose,fileAcl);
        try{
            var bytes=Utf8.GetBytes(name+"\n"+Process.GetCurrentProcess().Id+"\n"+key+"\n");
            file.Write(bytes,0,bytes.Length);file.Flush(true);return file;
        }catch{file.Dispose();throw;}
    }
    internal static bool Authenticate(SecurityIdentifier owner,SecurityIdentifier peer,string secret,string proof){
        if(peer==null||!owner.Equals(peer)||String.IsNullOrEmpty(secret)||proof==null||proof.Length!=secret.Length)return false;
        int diff=0;
        for(int i=0;i<secret.Length;i++)diff|=secret[i]^proof[i];
        return diff==0;
    }
    static string Line(TextReader input,int limit){
        var sb=new StringBuilder();
        for(int n=0;n<=limit;n++){
            int c=input.Read();
            if(c<0)return null;
            if(c=='\n')return sb.ToString().TrimEnd('\r');
            sb.Append((char)c);
        }
        throw new InvalidDataException();
    }
    static StreamWriter Writer(Stream stream){return new StreamWriter(stream,Utf8){AutoFlush=true,NewLine="\n"};}
    static void Run(ThreadStart action){
        var thread=new Thread(action){IsBackground=true};thread.Start();
    }
    readonly string name="fugavia-"+Guid.NewGuid().ToString("N"),secret;
    readonly FileStream address;
    volatile bool listening;
    public bool Listening{
        get{return listening;}
        set{listening=value;if(!value)Disconnect();}
    }
    readonly Func<McpProtocol,string,O,Task<O>> read;
    readonly object sync=new object();
    readonly Dictionary<NamedPipeServerStream,Connection> peers=new Dictionary<NamedPipeServerStream,Connection>();
    NamedPipeServerStream pending;
    bool stopped;
    sealed class Connection {
        public McpProtocol Protocol;
        public StreamWriter Output;
        public int Queued;
        public void Send(O message){
            if(message!=null)lock(Output)Output.WriteLine(Json.Print(message));
        }
    }
    NamedPipeServerStream Open(){
        var acl=new PipeSecurity();
        acl.SetAccessRuleProtection(true,false);
        acl.AddAccessRule(new PipeAccessRule(new SecurityIdentifier(WellKnownSidType.NetworkSid,null),
                                              PipeAccessRights.FullControl,AccessControlType.Deny));
        acl.AddAccessRule(new PipeAccessRule(User,PipeAccessRights.FullControl,AccessControlType.Allow));
        return new NamedPipeServerStream(name,PipeDirection.InOut,5,PipeTransmissionMode.Byte,
                                         PipeOptions.Asynchronous,8192,8192,acl);
    }
    public McpPipe(Func<McpProtocol,string,O,Task<O>> handler){
        read=handler;
        var bits=new byte[32];
        using(var rng=RandomNumberGenerator.Create())rng.GetBytes(bits);
        secret=Convert.ToBase64String(bits);
        pending=Open();
        try{address=Publish(name,secret);}catch{pending.Dispose();throw;}
        Run(Accept);
    }
    void Accept(){
        try{
            while(true){
                var stream=pending;
                stream.WaitForConnection();
                lock(sync){
                    if(stopped)return;
                    if(peers.Count>=4)stream.Dispose();
                    else{
                        peers.Add(stream,null);
                        Run(()=>Serve(stream));
                    }
                    pending=Open();
                }
            }
        }catch{Dispose();}
    }
    void Serve(NamedPipeServerStream stream){
        try{
            var input=new StreamReader(stream,Utf8,false);
            var output=Writer(stream);
            string first;
            using(var timer=new Timer(_=>stream.Dispose(),null,10000,Timeout.Infinite)){
                string proof=Line(input,64);
                SecurityIdentifier peer=null;
                stream.RunAsClient(delegate{
                    using(var who=WindowsIdentity.GetCurrent(true))if(who!=null)peer=who.User;
                });
                if(!Authenticate(User,peer,secret,proof))return;
                first=Line(input,65536);
            }
            if(String.IsNullOrEmpty(first))return;
            var protocol=new McpProtocol(delegate{
                lock(sync)return listening&&!stopped&&stream.IsConnected&&peers.ContainsKey(stream);
            },read);
            var link=new Connection{Protocol=protocol,Output=output};
            // Discovery is static. No UI or song access until the desktop switch is on.
            O response=protocol.Handle(Json.Parse(first));
            if(protocol.Client==null)return;
            link.Send(response);
            lock(sync){
                if(!peers.ContainsKey(stream)||stopped)return;
                peers[stream]=link;
            }
            while(stream.IsConnected){
                var line=Line(input,65536);
                if(String.IsNullOrEmpty(line))break;
                link.Send(protocol.Handle(Json.Parse(line)));
            }
        }catch(Exception){ /* Close only this peer. Never log transport input or secrets. */ }
        finally{stream.Dispose();lock(sync)peers.Remove(stream);}
    }
    public string[] Clients(){
        lock(sync)return peers.Values.Where(p=>p!=null).Select(p=>p.Protocol.Client+" ("+p.Protocol.Receipt+")").ToArray();
    }
    public void Changed(){
        lock(sync)foreach(var item in peers.ToArray()){
            var link=item.Value;
            if(link==null||Interlocked.Exchange(ref link.Queued,1)!=0)continue;
            ThreadPool.QueueUserWorkItem(delegate{
                try{link.Send(link.Protocol.Changed());}
                catch{item.Key.Dispose();}
                finally{Interlocked.Exchange(ref link.Queued,0);}
            });
        }
    }
    public void Disconnect(){
        NamedPipeServerStream[] list;
        lock(sync){list=peers.Keys.ToArray();peers.Clear();}
        foreach(var p in list)p.Dispose();
    }
    public void Dispose(){
        lock(sync){if(stopped)return;stopped=true;}
        listening=false;address.Dispose();pending.Dispose();Disconnect();
        try{
            var dir=new DirectoryInfo(DirectoryPath());
            CheckOwner(dir,dir.GetAccessControl());
            dir.Delete(false); // never delete nonempty folders or follow links
        }catch(IOException){}catch(UnauthorizedAccessException){}
    }

    [DllImport("kernel32.dll",SetLastError=true)]
    static extern bool GetNamedPipeServerProcessId(SafePipeHandle handle,out uint pid);
    static NamedPipeClientStream Connect(){
        var dir=new DirectoryInfo(DirectoryPath());
        if(!dir.Exists)return null;
        CheckOwner(dir,dir.GetAccessControl());
        if(!File.Exists(Address))return null;
        string path,proof;uint expected;
        using(var meta=new FileStream(Address,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete)){
            CheckOwner(new FileInfo(Address),meta.GetAccessControl());
            using(var r=new StreamReader(meta,Utf8,false)){
                path=Line(r,64);expected=UInt32.Parse(Line(r,16));proof=Line(r,64);
            }
        }
        Guid unused;
        if(!path.StartsWith("fugavia-",StringComparison.Ordinal)||!Guid.TryParseExact(path.Substring(8),"N",out unused)
           ||proof==null||proof.Length!=44)throw new InvalidDataException();
        var pipe=new NamedPipeClientStream(".",path,PipeDirection.InOut,PipeOptions.Asynchronous,TokenImpersonationLevel.Identification);
        try{
            pipe.Connect(2000);
            uint actual;
            if(!GetNamedPipeServerProcessId(pipe.SafePipeHandle,out actual)||expected!=actual)throw new UnauthorizedAccessException();
            Writer(pipe).WriteLine(proof);return pipe;
        }catch{pipe.Dispose();throw;}
    }
    internal static int Session(McpProtocol peer,Func<long> version){
        var input=new StreamReader(Console.OpenStandardInput(),Utf8,false);
        var output=Writer(Console.OpenStandardOutput());
        string line;
        while(!String.IsNullOrEmpty(line=Line(input,65536))){
            long before=version();O answer=peer.Handle(Json.Parse(line));
            if(answer!=null)output.WriteLine(Json.Print(answer));
            O notice=before!=version()?peer.Changed():null;
            if(notice!=null)output.WriteLine(Json.Print(notice));
        }
        return 0;
    }
    // This path runs before desktop, mutex, settings, Python and project initialization.
    public static int Relay(){
        try{
            var stdin=new StreamReader(Console.OpenStandardInput(),Utf8,false);
            var stdout=Writer(Console.OpenStandardOutput());
            using(var pipe=Connect()){
                if(pipe==null){
                    var offline=new McpProtocol(null,null);
                    string line;
                    while(!String.IsNullOrEmpty(line=Line(stdin,65536))){
                        O msg=offline.Handle(Json.Parse(line));
                        if(msg!=null)stdout.WriteLine(Json.Print(msg));
                    }
                    return 0;
                }
                Run(delegate{
                    try{
                        var output=Writer(pipe);string line;
                        while(!String.IsNullOrEmpty(line=Line(stdin,65536)))output.WriteLine(line);
                        output.WriteLine();
                    }catch{pipe.Dispose();}
                });
                var fromHost=new StreamReader(pipe,Utf8,false);
                string reply;
                while((reply=Line(fromHost,4194304))!=null)stdout.WriteLine(reply);
            }
            return 0;
        }catch{return 1;}
    }
}
}
