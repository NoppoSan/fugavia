using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Linq;
using Windows.Storage.Streams;
using System.Threading;
using System.Threading.Tasks;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Threading;
using Windows.Devices.Enumeration;
using Windows.Devices.Midi;

namespace Fugavia {
partial class Studio {
    Action<double> midiClock;
    MidiWindow activeMidi;
    void MidiPanel(){
        if(!CanSwitch()||doc==null||requesting)return;
        Silence();
        try{activeMidi=new MidiWindow(this);activeMidi.Show();}
        catch(Exception e){Error(e);}
        finally{activeMidi=null;}
    }
    L RecordedParts(MidiTake data,string voice){
        var all=new L();
        if(!config.A("monitorVoices").Contains(voice))throw new Exception("登録済みの音源を選んでください。");
        if(doc.A("tracks").Count+data.Notes.Count>128||doc.A("tracks").Rows.Sum(t=>t.A("notes").Count)+data.Count>250000)
            throw new Exception("曲の上限（128パート、25万音）を超えます。");
        foreach(var pair in data.Notes){
            int ch=pair.Key;
            bool drum=voice=="kit"||config.A("drumVoices").Contains(voice);
            int output=drum?9:ch;
            var rows=(L)Json.Clone(pair.Value);
            foreach(L row in rows.Lines)row[4]=output;
            var t=new O("id",Id(),"name",config.D("voices").S(voice)+"　Ch "+(ch+1),"mode","midi",
                "voice",voice,"color",Palette[(doc.A("tracks").Count+all.Count)%Palette.Length],
                "vol",-3,"pan",0,"mute",false,"solo",false,"notes",rows,"clips",new L(),"zones",new L(),
                "eq",new L(0,0,0),"channel",output,"drum",drum,"expressive",true,
                "cc",data.Automation.ContainsKey(ch)?data.Automation[ch]:new O());
            InsertGuitarAmp(t,voice);
            all.Add(t);
        }
        return all;
    }
    void AddTake(L all){
        if(all.Count==0)return;
        Change(()=>{doc.A("tracks").AddRange(all);tid=all.D(0).S("id");scopeAll=false;chosen.Clear();clipid="";});
        Tab("notes");Align();ShowTrack();
    }

    sealed partial class MidiWindow {
        readonly Studio ui;
        readonly Window dialog;
        string[] voices;
        readonly double start;
        readonly O selected;
        readonly DispatcherTimer poll=new DispatcherTimer{Interval=TimeSpan.FromMilliseconds(700)};
        readonly ComboBox source=Combo(new[]{"未接続","画面で演奏・PCキー"},0,280),destination=Combo(new[]{"未接続"},0,280);
        readonly ComboBox channel=Combo(new[]{"全チャンネル"}.Concat(Enumerable.Range(1,16).Select(i=>"Ch "+i)),0,136);
        readonly ComboBox voice,sendChannel;
        readonly ComboBox pads=Combo(new[]{"鍵盤・GM配列","16パッド" },0,150);
        readonly ComboBox first=Combo(Enumerable.Range(0,113).Select(i=>i.ToString()),36,81);
        readonly ComboBox listen=Combo(new[]{"内蔵音で聴く","音を出さずに録る"},0,165);
        readonly ComboBox backing=Combo(new[]{"演奏だけを録る","曲を聴きながら録る"},0,185);
        readonly TextBlock state=P("機器を探しています…",Mint),display=T("未受信",12,Muted,true),outState=P("",Mint);
        readonly Button record,stop,keep,redo,refresh,play,halt,bounce;
        readonly List<DeviceInformation> inputs=new List<DeviceInformation>(),outputs=new List<DeviceInformation>();
        MidiInPort port;
        IMidiOutPort output;
        DeviceWatcher watcher;
        MidiTake take;
        long zero;
        bool busy,closed,recording,accepted,armed,wasLoop;
        int revision,monitorId;
        CancellationTokenSource cancel;
        string sound;
        public MidiWindow(Studio owner){
            ui=owner;start=ui.cur;wasLoop=ui.loop;selected=ui.Track;
            voices=ui.config.A("monitorVoices").Cast<string>().ToArray();
            int chosen=Array.IndexOf(voices,ui.Track==null?"pno":ui.Track.S("voice"));
            voice=Combo(voices.Select(v=>ui.config.D("voices").S(v)),chosen,291);
            if(chosen<0)voice.Text="音源を選択";
            sendChannel=Combo(Enumerable.Range(1,16).Select(i=>"Ch "+i),ui.Track==null?0:ui.Track.I("channel"),95);
            refresh=Btn("再検索",async()=>await Scan());
            record=Btn("録音開始",Record,null,1);
            stop=Btn("停止",Stop);
            keep=Btn("新規パートに追加",Keep,null,1);
            redo=Btn("録り直す",Discard);
            play=Btn("選択パートを送る",()=>SendScore(false),null,3);
            bounce=Btn("送って音声も録る",()=>SendScore(true),"シンセの音声出力を録音機器につないでください。",3);
            halt=Btn("送信停止",()=>{if(cancel!=null)cancel.Cancel();});
            first.IsEnabled=false;
            var target=ui.Track==null?"パート未選択":ui.Track.S("name");
            var body=V(Row(T("入力　鍵盤・パッド・シンセ",14,Txt,true),refresh),Space(6),
                H(FieldGroup("MIDI入力",source),Gap(),FieldGroup("受信",channel)),
                H(FieldGroup("演奏方法",pads),Gap(),FieldGroup("先頭の番号",first),Gap(),FieldGroup("モニター",listen)),
                surface,
                H(FieldGroup("録音する音色",voice),Gap(),FieldGroup("伴奏",backing)),
                P("録音開始位置　"+Time(ui.tempo.Sec(start))+"　／　音符と強さ、ペダル、表情をチャンネル別に記録します。"),
                Space(6),H(record,stop,Gap(),keep,redo),Space(7),display,Space(4),state,Rule(),
                T("出力　外部音源を鳴らす",14,Txt,true),Space(4),
                H(FieldGroup("MIDI出力",destination),Gap(),FieldGroup("送信先",sendChannel)),
                P("「"+target+"」を再生位置から送ります。音色は機器側で選んでください。入力の自動転送はありません。"),
                Space(7),H(play,bounce,halt),outState,Rule(),Row(null,Btn("閉じる",Close)));
            dialog=ui.Dialog("MIDI 楽器",body,610);
            SetupKeyboard();
            source.SelectionChanged+=delegate{if(!busy)Connect();};
            destination.SelectionChanged+=delegate{Update();};
            pads.SelectionChanged+=delegate{
                ReleaseKeys();
                if(pads.SelectedIndex==1)voice.SelectedIndex=Array.IndexOf(voices,"clubkit");
                else if(Voice=="clubkit")voice.SelectedIndex=Array.IndexOf(voices,"pno");
                ResetSound();DrawKeyboard();Update();
            };
            foreach(var c in new[]{channel,voice,first,listen})
                c.SelectionChanged+=delegate{ResetSound();Update();};
            dialog.Loaded+=async delegate{await Scan();};
            dialog.Closing+=(s,e)=>{
                if(cancel!=null){cancel.Cancel();e.Cancel=true;outState.Text="送信を止めています。停止後に閉じてください。";return;}
                if(recording)Stop();
                if(!accepted&&take!=null&&take.Count>0&&!ConfirmDiscard()){e.Cancel=true;return;}
                closed=true;revision++;poll.Stop();Disconnect();
            };
            ui.InventoryChanged+=UpdateList;
            dialog.Closed+=delegate{ui.InventoryChanged-=UpdateList;};
            poll.Tick+=delegate{Poll();};poll.Start();
            Update();
        }
        void UpdateList(){
            if(recording||take!=null||busy||closed)return;
            var keep=Voice;voice.Items.Clear();
            voices=ui.config.A("monitorVoices").Cast<string>().ToArray();
            foreach(string v in voices)voice.Items.Add(ui.config.D("voices").S(v));
            voice.SelectedIndex=Array.IndexOf(voices,keep);
            Update();
        }
        string Voice{get{return voice.SelectedIndex<0?"":voices[voice.SelectedIndex];}}
        void Close(){dialog.Close();}
        public void Show(){dialog.ShowDialog();}
        void Update(){
            bool clean=!recording&&!busy&&cancel==null;
            source.IsEnabled=refresh.IsEnabled=clean;
            voice.IsEnabled=pads.IsEnabled=clean&&take==null;
            channel.IsEnabled=pads.IsEnabled&&!Virtual;
            surface.IsEnabled=cancel==null&&!busy;
            listen.IsEnabled=!busy;
            first.IsEnabled=pads.IsEnabled&&!Virtual&&pads.SelectedIndex==1;
            backing.IsEnabled=clean&&ui.tempo.End>start;
            record.IsEnabled=clean&&take==null&&(port!=null||Virtual)&&Voice!=""&&ui.doc.A("tracks").Count<128;
            stop.IsEnabled=recording;
            keep.IsEnabled=clean&&take!=null&&take.Count>0;
            redo.IsEnabled=clean&&take!=null;
            destination.IsEnabled=sendChannel.IsEnabled=clean;
            play.IsEnabled=clean&&destination.SelectedIndex>0&&selected!=null&&selected.A("notes").Any();
            bounce.IsEnabled=play.IsEnabled&&take==null&&ui.doc.A("tracks").Count<128;
            halt.IsEnabled=cancel!=null;
        }
        void ResetSound(){
            monitorId++;
            ui.CallQuiet("monitor",new O("stop",true));
        }
        void Disconnect(){
            ReleaseKeys();
            if(watcher!=null){
                watcher.Removed-=Removed;
                try{watcher.Stop();}catch{}
                watcher=null;
            }
            if(port!=null){
                port.MessageReceived-=Receive;
                port.Dispose();port=null;
            }
            ResetSound();
        }
        async Task Scan(){
            if(closed||busy||recording||cancel!=null)return;
            busy=true;revision++;Disconnect();Update();
            state.Text="機器を探しています…";outState.Text="";
            try{
                source.SelectedIndex=destination.SelectedIndex=0;DrawKeyboard();
                while(source.Items.Count>2)source.Items.RemoveAt(2);
                while(destination.Items.Count>1)destination.Items.RemoveAt(1);
                inputs.Clear();outputs.Clear();
                var incoming=await Complete(DeviceInformation.FindAllAsync(MidiInPort.GetDeviceSelector()));
                if(closed)return;
                foreach(var d in incoming){inputs.Add(d);source.Items.Add(d.Name);}
                var outgoing=await Complete(DeviceInformation.FindAllAsync(MidiOutPort.GetDeviceSelector()));
                if(closed)return;
                foreach(var d in outgoing){outputs.Add(d);destination.Items.Add(d.Name);}
                state.Text=inputs.Count==0?"外部入力がありません。「画面で演奏・PCキー」で試せます。接続後は再検索してください。":"入力を選ぶと演奏できます。16パッドでは先頭のノート番号を合わせます。";
                if(outputs.Count==0)outState.Text="出力機器が見つかりません。";
            }catch(Exception ex){state.Text="機器を検索できません。"+ex.Message;}
            finally{busy=false;Update();}
        }
        async void Connect(){
            if(closed||busy||recording)return;
            int id=++revision;
            Disconnect();DrawKeyboard();Update();state.Text="未接続";
            if(source.SelectedIndex<=0)return;
            if(Virtual){
                channel.SelectedIndex=0;
                state.Text="画面のボタンか、表示の英数字キーで演奏。Shiftで強く弾けます。";
                return;
            }
            busy=true;Update();
            try{
                string device=inputs[source.SelectedIndex-2].Id;
                var p=await Complete(MidiInPort.FromIdAsync(device));
                if(closed||revision!=id){if(p!=null)p.Dispose();return;}
                if(p==null)throw new Exception("機器が使用中か切断されています。");
                port=p;
                watcher=DeviceInformation.CreateWatcher(MidiInPort.GetDeviceSelector());
                watcher.Removed+=Removed;watcher.Start();
                port.MessageReceived+=Receive;
                state.Text=Voice==""?"録音用の音源を選択してください。":"演奏待ち。録音開始までは試し弾きです。";
            }catch(Exception ex){Disconnect();state.Text="接続できません。"+ex.Message;}
            finally{busy=false;Update();}
        }
        void Removed(DeviceWatcher w,DeviceInformationUpdate info){
            string device=info.Id;
            ui.Dispatcher.BeginInvoke(new Action(()=>{
                if(closed||watcher!=w||port==null||port.DeviceId!=device)return;
                if(recording)Stop();
                Disconnect();source.SelectedIndex=0;
                state.Text="入力が切断されました。停止までの音符は追加できます。";Update();
            }));
        }
        void Receive(MidiInPort from,MidiMessageReceivedEventArgs e){
            long stamp=Stopwatch.GetTimestamp();
            try{
                var raw=e.Message.RawData;
                if(raw.Length!=3)return;
                byte[] msg=new byte[3];
                using(var reader=DataReader.FromBuffer(raw))reader.ReadBytes(msg);
                if((msg[0]&240)!=128&&(msg[0]&240)!=144&&(msg[0]&240)!=176)return;
                ui.Dispatcher.BeginInvoke(new Action(()=>{if(!closed&&port==from)Input(msg,stamp);}));
            }catch(ObjectDisposedException){}
        }
        void Input(byte[] msg,long stamp){
            int n;
            if(!MidiTake.Decode(msg,channel.SelectedIndex-1,pads.SelectedIndex==1?first.SelectedIndex:-1,out n)){
                if(pads.SelectedIndex==1&&(msg[0]&240)==144)display.Text="範囲外の番号 "+msg[1]+"　先頭の番号を確認してください。";
                return;
            }
            if(cancel!=null)return;
            if(recording&&!armed){
                take.Feed((stamp-zero)/(double)Stopwatch.Frequency,msg[0],n,msg[2]);
                if(take.Full){Stop();state.Text="録音上限で停止しました。ここまでの演奏を追加できます。";return;}
            }
            display.Text="Ch "+(1+(msg[0]&15))+((msg[0]&240)==176?"　CC ":"　音 ")+n+"　値 "+msg[2]+
                (take!=null?"　／　"+take.Count+" 音":"");
            if(listen.SelectedIndex==0&&Voice!="")
                Monitor(new O("voice",Voice,"msg",new L((int)msg[0],n,(int)msg[2])));
        }
        async void Monitor(O args){
            int id=monitorId;
            try{await ui.engine.Send("monitor",args);}
            catch(Exception ex){if(!closed&&id==monitorId){listen.SelectedIndex=1;state.Text=ex.Message;}}
        }
        void Poll(){
            if(closed||(port==null&&!Virtual))return;
            if(armed&&!ui.playing){Stop();state.Text="曲の再生を開始できませんでした。";return;}
            if(listen.SelectedIndex==0)Monitor(new O("poll",true));
        }
        void Record(){
            if(!record.IsEnabled)return;
            ReleaseKeys();ResetSound();
            sound=Voice;take=new MidiTake(ui.tempo,start);recording=true;
            armed=backing.IsEnabled&&backing.SelectedIndex==1;
            zero=Stopwatch.GetTimestamp();Update();
            state.Text=armed?"伴奏の開始を待っています…":"録音中　弾き終わったら「停止」を押してください。";
            if(armed){
                ui.loop=false;ui.cur=ui.anchor=start;
                ui.midiClock=beat=>{
                    if(!armed||!recording)return;
                    zero=Stopwatch.GetTimestamp()-(long)((ui.tempo.Sec(beat)-ui.tempo.Sec(start))*Stopwatch.Frequency);
                    armed=false;state.Text="録音中　伴奏は最後まで再生します。";
                };
                ui.StartAudio();
            }
        }
        void Stop(){
            if(!recording)return;
            ReleaseKeys();
            recording=armed=false;
            take.Finish((Stopwatch.GetTimestamp()-zero)/(double)Stopwatch.Frequency);
            ui.midiClock=null;ui.Silence();ui.loop=wasLoop;ui.Seek(start);
            ResetSound();
            state.Text=take.Count>0?take.Count+" 音を記録しました。追加してからピアノロールで直せます。":"録音した音がありません。";
            if(take.Count==0)take=null;
            Update();
        }
        bool ConfirmDiscard(){
            return MessageBox.Show(dialog,"追加していない演奏を破棄しますか？","MIDI",MessageBoxButton.YesNo,MessageBoxImage.Question,MessageBoxResult.No)==MessageBoxResult.Yes;
        }
        void Discard(){
            if(take==null||!ConfirmDiscard())return;
            take=null;state.Text="録音待ち";Update();
        }
        public bool ReadyForAgent{get{return !closed&&!busy&&!recording&&cancel==null&&take!=null&&take.Count>0;}}
        public L AgentTake(){Need(ReadyForAgent);return ui.RecordedParts(take,sound);}
        public object AgentIdentity{get{return take;}}
        public void FinishAgentTake(){accepted=true;Close();}
        public async Task<bool> RemoteKey(O x){
            if(!Virtual||closed||busy||cancel!=null||Voice==""||Padded!=(x.S("kind")=="pad"))return false;
            int key=x.I("pitch")-(Padded?first.SelectedIndex:root);
            Need(key>=0&&key<tiles.Count&&!down.ContainsKey(key),"画面鍵盤の範囲外です。");
            int n=x.I("pitch");
            down[key]=n;PaintKey(key,true);
            Input(new byte[]{(byte)(Padded?153:144),(byte)n,(byte)x.I("velocity",85)},Stopwatch.GetTimestamp());
            try{await Task.Delay((int)(1000*x.N("duration",.38)));}
            finally{if(!closed)Release(key);}
            return true;
        }
        async void Keep(){
            if(!keep.IsEnabled)return;
            busy=true;Update();
            try{
                var parts=ui.RecordedParts(take,sound);
                var merged=ui.doc.Copy();merged.A("tracks").AddRange(parts);
                await ui.engine.Ask("validate",new O("doc",merged));
                if(closed)return;
                ui.AddTake(parts);accepted=true;Close();
                ui.Notify(parts.Count+" パートを追加しました。Ctrl+Z で取り消せます。");
            }catch(Exception e){state.Text=e.Message;}
            finally{busy=false;Update();}
        }
        async void SendScore(bool capture){
            if(!play.IsEnabled||(capture&&!bounce.IsEnabled))return;
            int ch=sendChannel.SelectedIndex;
            var seq=MidiSignal.Score(selected,ui.tempo,start,ch);
            if(seq.Count==0){outState.Text="再生位置より後に音符がありません。";return;}
            string id=outputs[destination.SelectedIndex-1].Id;
            cancel=new CancellationTokenSource();
            var token=cancel.Token;
            bool started=false;
            Update();ResetSound();outState.Text="出力を開いています…";
            try{
                O options=capture?await ui.ChooseAudioInput(dialog,true):null;
                if(capture&&options==null)throw new OperationCanceledException();
                token.ThrowIfCancellationRequested();
                output=await Complete(MidiOutPort.FromIdAsync(id));
                token.ThrowIfCancellationRequested();
                if(output==null)throw new Exception("機器を開けません。");
                if(capture){
                    await ui.engine.Ask("record",options);started=true;
                }
                outState.Text=(capture?"● 録音・送信中　Ch ":"送信中　Ch ")+(ch+1);
                await Task.Run(()=>{
                    var sender=new MidiSender(data=>{
                        using(var writer=new DataWriter()){
                            writer.WriteBytes(data);
                            output.SendBuffer(writer.DetachBuffer());
                        }
                    },ch);
                    var timer=Stopwatch.StartNew();
                    try{
                        foreach(var e in seq){
                            double left;
                            while((left=e.When-timer.Elapsed.TotalSeconds)>.001){
                                if(token.WaitHandle.WaitOne((int)Math.Min(50,Math.Max(1,left*1000-1))))break;
                            }
                            token.ThrowIfCancellationRequested();
                            sender.Play(e.Data);
                        }
                    }finally{sender.Stop();}
                },token);
                if(started)await Task.Delay(800,token);
                outState.Text="送信が終わりました。";
            }catch(OperationCanceledException){outState.Text="送信を停止しました。";}
            catch(Exception ex){outState.Text="出力を確認してください。"+ex.Message;}
            if(output!=null){try{output.Dispose();}catch{}output=null;}
            if(started){
                try{await FinishCapture();}
                catch(Exception e){outState.Text="録音を追加できません。"+e.Message;}
            }
            cancel.Dispose();cancel=null;Update();
        }
        async Task FinishCapture(){
            await ui.AddRecording(start);outState.Text+="　録音を追加しました。";
        }
    }
}
}
