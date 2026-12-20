using System;
using System.IO;
using System.Text;
using System.Linq;
using System.Collections.Generic;
using System.Threading.Tasks;
using System.Globalization;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Controls.Primitives;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Threading;
using System.Windows.Interop;
using System.Runtime.InteropServices;
using Microsoft.Win32;
using Brush=System.Windows.Media.Brush;
using Button=System.Windows.Controls.Button;
using System.Diagnostics;
using Windows.Storage;
using Windows.Media.MediaProperties;
using Windows.Media.Transcoding;
namespace Fugavia {
partial class Studio {
    static async Task<T> Complete<T>(Windows.Foundation.IAsyncOperation<T> task){
        var info=(Windows.Foundation.IAsyncInfo)task;
        while((int)info.Status==0)await Task.Delay(25);
        return task.GetResults();
    }
    static async Task ConvertAudio(string source,string target,bool m4a){
        var input=await Complete(StorageFile.GetFileFromPathAsync(source));
        var folder=await Complete(StorageFolder.GetFolderFromPathAsync(Path.GetDirectoryName(target)));
        var file=await Complete(folder.CreateFileAsync(Path.GetFileName(target),CreationCollisionOption.FailIfExists));
        var profile=m4a?MediaEncodingProfile.CreateM4a(AudioEncodingQuality.High):MediaEncodingProfile.CreateWav(AudioEncodingQuality.High);
        if(!m4a)profile.Audio=AudioEncodingProperties.CreatePcm(44100,2,16);
        else{profile.Audio.SampleRate=44100;profile.Audio.Bitrate=192000;}
        var result=await Complete(new MediaTranscoder().PrepareFileTranscodeAsync(input,file,profile));
        if(!result.CanTranscode)throw new Exception("Windows で変換できない音声です。"+result.FailureReason);
        var task=result.TranscodeAsync();
        while((int)((Windows.Foundation.IAsyncInfo)task).Status==0)await Task.Delay(25);
        task.GetResults();
    }
    async Task<O> Ingest(string project,string path){
        if(Path.GetExtension(path).ToLowerInvariant()!=".m4a")return await engine.Ask("import",new O("id",project,"path",path));
        if(new FileInfo(path).Length>550000000)throw new Exception("1ファイル550 MBまでです。");
        var target=Path.Combine(Path.GetTempPath(),"Fugavia-"+Guid.NewGuid().ToString("N")+".wav");
        try{
            await ConvertAudio(path,target,false);
            return await engine.Ask("import",new O("id",project,"name",Path.GetFileNameWithoutExtension(path)+".wav","path",target));
        }finally{if(File.Exists(target))File.Delete(target);}
    }
}
}