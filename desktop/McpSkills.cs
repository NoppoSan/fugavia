using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Collections.Generic;
using System.Text.RegularExpressions;
using System.Security.Cryptography;

namespace Fugavia {
// Immutable per-connection snapshot. No client string becomes a file-system path.
sealed class McpSkills {
    const string Scheme="skill://";
    static readonly Encoding Utf8=new UTF8Encoding(false,true);
    readonly O files=new O(),skills=new O();
    readonly L entries=new L(),prompts=new L(),summaries=new L();
    public L Entries{get{return entries;}}
    public L Prompts{get{return prompts;}}
    public L Summaries{get{return summaries;}}
    static bool Plain(FileSystemInfo file){
        return file.Exists&&(file.Attributes&FileAttributes.ReparsePoint)==0;
    }
    static string Digest(byte[] bytes){
        using(var sha=SHA256.Create())return "sha256:"+BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-","").ToLowerInvariant();
    }
    static string Read(FileInfo f,string uri,L manifest,ref long remaining){
        if(!Plain(f)||f.Length<=0||f.Length>remaining)throw new InvalidDataException();
        byte[] raw=new byte[(int)f.Length];
        using(var stream=f.OpenRead()){
            int pos=0;
            while(pos<raw.Length){
                int n=stream.Read(raw,pos,raw.Length-pos);
                if(n<=0)throw new InvalidDataException();
                pos+=n;
            }
            if(stream.ReadByte()!=-1)throw new InvalidDataException();
        }
        var text=Utf8.GetString(raw);
        if(text.Any(c=>Char.IsControl(c)&&c!='\t'&&c!='\r'&&c!='\n'))throw new InvalidDataException();
        manifest.Add(new O("uri",uri,"size",raw.Length,"digest",Digest(raw)));
        remaining-=raw.Length;
        return text;
    }
    void Load(DirectoryInfo folder){
        string name=folder.Name;
        if(!Plain(folder)||name.Length>64||!Regex.IsMatch(name,@"\A[a-z0-9]+(-[a-z0-9]+)*\z")||skills.ContainsKey(name))return;
        var children=folder.EnumerateFileSystemInfos().Take(3).ToList();
        if(!children.Any(c=>c.Name=="SKILL.md"&&c is FileInfo)||
           children.Any(c=>!Plain(c)||(c.Name!="SKILL.md"&&!(c is DirectoryInfo&&c.Name=="references"))))return;
        var manifest=new L();long left=65536;
        string root=Scheme+name+"/",uri=root+"SKILL.md";
        string text=Read(new FileInfo(Path.Combine(folder.FullName,"SKILL.md")),uri,manifest,ref left);
        // Intentionally support only two plain scalars. Never evaluate YAML tags or includes.
        var lines=text.TrimStart('\uFEFF').Replace("\r\n","\n").Split('\n');
        if(lines.Length<5||lines[0]!="---"||lines[1]!="name: "+name||lines[3]!="---"||
           !lines[2].StartsWith("description: ",StringComparison.Ordinal)||!lines.Skip(4).Any(x=>x.Trim()!=""))return;
        string description=lines[2].Substring(13);
        if(description.Length<1||description.Length>300||description.Trim()!=description||
           !Char.IsLetterOrDigit(description[0])||description.Contains(": ")||description.Contains(" #"))return;
        var sources=new O(uri,text);
        var refs=children.OfType<DirectoryInfo>().FirstOrDefault();
        if(refs!=null){
            var items=refs.EnumerateFileSystemInfos().Take(9).ToList();
            if(items.Count>8)return;
            foreach(var f in items.OrderBy(x=>x.Name,StringComparer.Ordinal)){
                if(!(f is FileInfo)||!Regex.IsMatch(f.Name,@"\A[a-zA-Z0-9_-]{1,64}\.md\z"))return;
                string link=root+"references/"+f.Name;
                sources[link]=Read((FileInfo)f,link,manifest,ref left);
            }
        }
        var fm=new O("name",name,"description",description);
        var row=new O("uri",uri,"frontmatter",fm,"resources",manifest);
        var extra=new L();
        foreach(var pair in sources){
            files.Add(pair.Key,pair.Value);
            if(pair.Key!=uri)extra.Add(new O("uri",pair.Key,"text",pair.Value));
        }
        entries.Add(row);
        skills.Add(name,new O("name",name,"uri",uri,"text",text,"references",extra));
        prompts.Add(new O("name",name,"description",description,"arguments",new L()));
        summaries.Add(new O("name",name,"description",description,"uri",uri));
    }
    public readonly List<string> Additional=new List<string>();
    public McpSkills(){
        var app=AppDomain.CurrentDomain.BaseDirectory;
        foreach(var parent in new[]{"spec","support"}){
            try{
                var location=new DirectoryInfo(Path.Combine(app,parent));
                var root=new DirectoryInfo(Path.Combine(location.FullName,"skills"));
                if(!Plain(location)||!Plain(root))continue;
                foreach(var folder in root.EnumerateDirectories().Take(128).OrderBy(x=>x.Name,StringComparer.Ordinal)){
                    if(entries.Count>=64)break;
                    try{
                        int before=entries.Count;Load(folder);
                        if(parent=="support"&&entries.Count>before)Additional.Add(folder.Name);
                    }
                    catch(IOException){}
                    catch(InvalidDataException){}
                    catch(UnauthorizedAccessException){}
                    catch(ArgumentException){}
                }
            }catch(IOException){}
            catch(UnauthorizedAccessException){}
        }
    }
    public O Entry(string uri){return entries.Rows.FirstOrDefault(row=>row.S("uri")==uri);}
    public O ByName(string name){return skills.V(name) as O;}
    public string Content(string uri){return files.V(uri) as string;}
    public O Prompt(string name){
        var skill=ByName(name);
        if(skill==null)return null;
        var messages=new L();
        foreach(var source in new[]{skill}.Concat(skill.A("references").Rows))
            messages.Add(new O("role","user","content",new O("type","text","text",source.S("text"))));
        return new O("messages",messages);
    }
}
}
