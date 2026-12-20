using System;
using System.IO;
using System.Reflection;
using System.Runtime.InteropServices;
using Microsoft.Win32;

namespace Fugavia {
static class SongAssociation {
    const string Root=@"Software\Classes\";
    const string Type="Fugavia.Song.1";
    const string Ext=".fuga";
    const string Verb=@"\shell\open\command";
    [DllImport("shell32.dll")] static extern void SHChangeNotify(int code,uint flags,IntPtr a,IntPtr b);
    public static string Command(string path){return "\""+path+"\" \"%1\"";}
    public static void Set(bool add){
        string exe=Assembly.GetEntryAssembly().Location;
        var user=Registry.CurrentUser;
        using(var current=user.OpenSubKey(Root+Type+Verb)){
            if(current!=null&&!String.Equals(current.GetValue(null) as string,Command(exe),StringComparison.OrdinalIgnoreCase))
                throw new InvalidOperationException("別の Fugavia の登録があるため変更しません。");
            if(!add&&current==null)return;
        }
        string ext=Root+Ext;
        if(add){
            using(var type=user.CreateSubKey(Root+Type))type.SetValue(null,"Fugavia Song");
            using(var command=user.CreateSubKey(Root+Type+Verb))command.SetValue(null,Command(exe));
            using(var icon=user.CreateSubKey(Root+Type+@"\DefaultIcon"))icon.SetValue(null,"\""+exe+"\",0");
            using(var key=user.CreateSubKey(ext)){
                if(String.IsNullOrEmpty(key.GetValue(null) as string))key.SetValue(null,Type);
                using(var choices=key.CreateSubKey("OpenWithProgids"))choices.SetValue(Type,new byte[0],RegistryValueKind.None);
            }
        }else{
            using(var key=user.OpenSubKey(ext,true))if(key!=null){
                if(key.GetValue(null) as string==Type)key.DeleteValue("",false);
                using(var choices=key.OpenSubKey("OpenWithProgids",true))if(choices!=null)choices.DeleteValue(Type,false);
            }
            foreach(string part in new[]{Verb,@"\DefaultIcon",@"\shell\open",@"\shell",""}){
                string path=Root+Type+part;
                using(var key=user.OpenSubKey(path,true)){
                    if(key==null)continue;
                    if(part==Verb||part==@"\DefaultIcon"||part=="")key.DeleteValue("",false);
                    if(key.ValueCount>0||key.SubKeyCount>0)continue;
                }
                user.DeleteSubKey(path,false);
            }
        }
        SHChangeNotify(0x08000000,0,IntPtr.Zero,IntPtr.Zero);
    }
}

partial class Studio {
    void Association(bool add){
        if(!Confirm(add?"このWindowsユーザーに .fuga を登録しますか？ 既定のアプリが別にある場合はWindowsの設定で選択してください。":
                        "この Fugavia が登録した .fuga の関連付けを外しますか？"))return;
        SongAssociation.Set(add);
        Notify(add?".fuga を登録しました。":".fuga の登録を外しました。");
    }
}
}
