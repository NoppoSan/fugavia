// Fugavia x64 isolated device runner. No plugin is loaded into the studio server.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <io.h>
#include <fcntl.h>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>
#include <stdexcept>
#include <algorithm>
#include <clap/entry.h>
#include <clap/factory/plugin-factory.h>
#include <clap/plugin.h>
#include <clap/plugin-features.h>
#include <clap/host.h>
#include <clap/ext/audio-ports.h>
#include <clap/ext/latency.h>
#include <clap/ext/note-ports.h>
#include <clap/ext/params.h>
#include "pluginterfaces/vst/ivstaudioprocessor.h"
#include "pluginterfaces/vst/ivsteditcontroller.h"
#include "pluginterfaces/vst/ivsthostapplication.h"
#include "pluginterfaces/vst/ivstparameterchanges.h"
#include "pluginterfaces/vst/ivstevents.h"
#include "pluginterfaces/vst/ivstprocesscontext.h"
#define TSF_IMPLEMENTATION
#include "tsf/tsf.h"
using namespace Steinberg;
using namespace Steinberg::Vst;
using std::string;
using std::vector;
constexpr int B=512,F=44100;
struct Note {uint32_t pos,type,key,value;};
struct Control {uint32_t id;float value;};
struct Param {uint32_t id; string name; double lo,hi,initial,step;void* cookie=nullptr;};
static void check(bool ok,const char *err){if(!ok)throw std::runtime_error(err);}
static FILE*out;
static string json(const string &msg){
 string z="\"";for(unsigned char ch:msg){if(ch=='\"'||ch=='\\')z+='\\';if(ch>=32)z+=ch;}return z+'\"';
}
static string utf8(const TChar *w){
 int n=0;while(n<128&&w[n])++n;char dst[520]={};
 WideCharToMultiByte(CP_UTF8,0,(const WCHAR*)w,n,dst,519,nullptr,nullptr);return dst;
}
struct Device {
 string name,vendor;bool instrument=false;vector<Param> params;vector<string> presets;int latency=0;
 virtual ~Device()=default;
 void report(){
   fprintf(out,"{\"name\":%s,\"vendor\":%s,\"kind\":\"%s\",\"latency\":%d,\"params\":[",json(name).c_str(),json(vendor).c_str(),instrument?"instrument":"fx",latency);
   bool prev=false;
   for(auto&p:params){
    if(!std::isfinite(p.lo+p.hi+p.initial+p.step)||p.hi<=p.lo)continue;
    fprintf(out,"%s{\"id\":\"%u\",\"name\":%s,\"min\":%.10g,\"max\":%.10g,\"initial\":%.10g,\"step\":%.10g}",prev?",":"",p.id,json(p.name).c_str(),p.lo,p.hi,std::clamp(p.initial,p.lo,p.hi),p.step);prev=true;
   }
   fprintf(out,"],\"presets\":[");prev=false;
   for(auto&p:presets){fprintf(out,"%s%s",prev?",":"",json(p).c_str());prev=true;}
   fprintf(out,"]}\n");fflush(out);
 }
 virtual void run(float* in,float* res,unsigned n,const Note* ev,int ne,const Control* par,int np,long long at,double tempo)=0;
};
struct Font:Device {
 tsf *font; int preset=0;
 Font(const wchar_t*path){
  FILE*f=_wfopen(path,L"rb");check(f,"sf2 open");
  _fseeki64(f,0,SEEK_END);auto n=_ftelli64(f);rewind(f);
  check(n>64&&n<1100000000,"sf2 size");vector<char> buf(n);
  check(fread(buf.data(),1,n,f)==(size_t)n,"sf2 read");fclose(f);
  font=tsf_load_memory(buf.data(),(int)n);check(font&&tsf_get_presetcount(font)>0,"sf2 format");
  tsf_set_output(font,TSF_STEREO_INTERLEAVED,F,-5);tsf_set_max_voices(font,192);
  instrument=true;name="SoundFont";vendor="SF2";
  for(int i=0;i<tsf_get_presetcount(font)&&i<4096;i++)presets.push_back(tsf_get_presetname(font,i));
  if(presets.size()>1)params.push_back({0,"Preset",0.,double(presets.size()-1),0.,1.});
  tsf_channel_set_presetindex(font,0,0);
 }
 ~Font(){tsf_close(font);}
 void run(float*,float*x,unsigned n,const Note*ev,int ne,const Control*p,int np,long long,double)override{
  for(int i=0;i<np;i++)if(!p[i].id)tsf_channel_set_presetindex(font,0,preset=(int)p[i].value);
  unsigned off=0;
  for(int i=0;i<ne;i++){
   auto v=ev[i]; if(v.pos>off)tsf_render_float(font,x+off*2,v.pos-off,0);off=v.pos;
   if(v.type==1)tsf_channel_note_on(font,0,v.key,v.value/127.f);
   else if(v.type==2)tsf_channel_midi_control(font,0,v.key,v.value);
   else tsf_channel_note_off(font,0,v.key);
  }
  if(n>off)tsf_render_float(font,x+2*off,n-off,0);
 }
};
struct Stereo:Device{
 float l[B],r[B],a[B],b[B];float*input[2]={l,r},*output[2]={a,b};int ins=2,outs=2;
 void before(float*x,int n){for(int k=0;k<n;k++){l[k]=ins==1?(x[2*k]+x[2*k+1])*.5f:x[k*2];r[k]=x[k*2+1];a[k]=b[k]=0;}}
 void after(float*x,int n){for(int k=0;k<n;k++){x[2*k]=a[k];x[2*k+1]=outs==1?a[k]:b[k];}}
};
static void emptyCall(const clap_host_t*){}
static const void* noExt(const clap_host_t*,const char*){return nullptr;}
static clap_host_t host={CLAP_VERSION,nullptr,"Fugavia","Fugavia","","1.0",noExt,emptyCall,emptyCall,emptyCall};
union CE {clap_event_header_t hdr;clap_event_note_t note;clap_event_midi_t midi;clap_event_param_value_t param;};
using CEList=vector<CE>;
static uint32_t eventsCount(const clap_input_events_t*e){return (uint32_t)((CEList*)e->ctx)->size();}
static const clap_event_header_t*eventAt(const clap_input_events_t*e,uint32_t i){return &(*(CEList*)e->ctx)[i].hdr;}
static bool discard(const clap_output_events_t*,const clap_event_header_t*){return true;}
struct Clap:Stereo{
 const clap_plugin_entry_t*entry; const clap_plugin_t*plug=nullptr; bool midi=false,playing=false;
 Clap(HMODULE mod,const char*path){
  entry=(const clap_plugin_entry_t*)GetProcAddress(mod,"clap_entry");
  check(entry&&clap_version_is_compatible(entry->clap_version)&&entry->init(path),"CLAP entry");
  auto f=(const clap_plugin_factory_t*)entry->get_factory(CLAP_PLUGIN_FACTORY_ID);
  check(f&&f->get_plugin_count(f),"CLAP factory");
  auto d=f->get_plugin_descriptor(f,0);check(d,"CLAP descriptor");name=d->name;vendor=d->vendor?d->vendor:"";
  if(d->features)for(auto s=d->features;*s;++s)if(!strcmp(*s,CLAP_PLUGIN_FEATURE_INSTRUMENT))instrument=true;
  plug=f->create_plugin(f,&host,d->id);check(plug&&plug->init(plug),"CLAP init");
  auto ports=(const clap_plugin_audio_ports_t*)plug->get_extension(plug,CLAP_EXT_AUDIO_PORTS);
  check(ports&&ports->count(plug,false),"CLAP audio out");
  clap_audio_port_info_t info{};
  ins=ports->count(plug,true)&&ports->get(plug,0,true,&info)?info.channel_count:0;
  outs=ports->get(plug,0,false,&info)?info.channel_count:0;
  check(outs>=1&&outs<=2&&ins<=2,"CLAP channels");
  instrument|=ins==0;
  auto notes=(const clap_plugin_note_ports_t*)plug->get_extension(plug,CLAP_EXT_NOTE_PORTS);
  clap_note_port_info_t note{};
  if(notes&&notes->count(plug,true)&&notes->get(plug,0,true,&note))midi=(note.supported_dialects&CLAP_NOTE_DIALECT_MIDI)!=0;
  auto p=(const clap_plugin_params_t*)plug->get_extension(plug,CLAP_EXT_PARAMS);
  if(p)for(uint32_t j=0;j<p->count(plug)&&params.size()<1024&&j<8192;j++){
   clap_param_info_t pi{};if(!p->get_info(plug,j,&pi)||pi.flags&(CLAP_PARAM_IS_HIDDEN|CLAP_PARAM_IS_READONLY))continue;
   double init=pi.default_value;p->get_value(plug,pi.id,&init);
   params.push_back({pi.id,pi.name,pi.min_value,pi.max_value,init,pi.flags&CLAP_PARAM_IS_STEPPED?1.:0.,pi.cookie});
  }
  check(plug->activate(plug,F,1,B),"CLAP activation");
  auto lat=(const clap_plugin_latency_t*)plug->get_extension(plug,CLAP_EXT_LATENCY);
  if(lat)latency=lat->get(plug);
  check(plug->start_processing(plug),"CLAP start");playing=true;
 }
 ~Clap(){if(playing)plug->stop_processing(plug);plug->deactivate(plug);plug->destroy(plug);entry->deinit();}
 void run(float*x,float*y,unsigned n,const Note*ev,int ne,const Control*p,int np,long long at,double bpm)override{
  before(x,n);CEList es;
  for(int j=0;j<np;j++)for(auto &meta:params)if(meta.id==p[j].id){
    CE m{};auto&v=m.param;v.header={sizeof(v),0,0,CLAP_EVENT_PARAM_VALUE,0};v.param_id=p[j].id;v.value=p[j].value;v.cookie=meta.cookie;
    v.note_id=v.port_index=v.channel=v.key=-1;es.push_back(m);break;
  }
  for(int i=0;i<ne;i++){
    CE m{};auto v=ev[i];
    if(midi){auto&z=m.midi;z.header={sizeof(z),v.pos,0,CLAP_EVENT_MIDI,0};z.data[0]=v.type==2?0xb0:v.type?0x90:0x80;z.data[1]=v.key;z.data[2]=v.value;}
    else if(v.type!=2){auto&z=m.note;z.header={sizeof(z),v.pos,0,(uint16_t)(v.type?CLAP_EVENT_NOTE_ON:CLAP_EVENT_NOTE_OFF),0};z.note_id=-1;z.key=v.key;z.velocity=v.value/127.;}
    else continue;es.push_back(m);
  }
  clap_input_events_t list{&es,eventsCount,eventAt};clap_output_events_t sink{nullptr,discard};
  clap_audio_buffer_t i{},o{};i.data32=input;i.channel_count=ins;o.data32=output;o.channel_count=outs;
  clap_process_t ctx{};ctx.steady_time=at;ctx.frames_count=n;ctx.audio_inputs=ins?&i:nullptr;ctx.audio_inputs_count=ins?1:0;ctx.audio_outputs=&o;ctx.audio_outputs_count=1;ctx.in_events=&list;ctx.out_events=&sink;
  clap_event_transport_t tr{};tr.header={sizeof(tr),0,0,CLAP_EVENT_TRANSPORT,0};tr.flags=CLAP_TRANSPORT_IS_PLAYING|CLAP_TRANSPORT_HAS_TEMPO|CLAP_TRANSPORT_HAS_SECONDS_TIMELINE;tr.tempo=bpm;tr.song_pos_seconds=(int64_t)((double)at*CLAP_SECTIME_FACTOR/F);ctx.transport=&tr;
  check(plug->process(plug,&ctx)!=CLAP_PROCESS_ERROR,"CLAP process");
  after(y,n);
 }
};

#define IMPL(T) tresult PLUGIN_API queryInterface(const TUID uid,void**obj)override{ \
 *obj=nullptr;if(memcmp(uid,T##_iid,16)&&memcmp(uid,FUnknown_iid,16))return kNoInterface; \
 *obj=static_cast<T*>(this);addRef();return kResultOk;} \
 uint32 PLUGIN_API addRef()override{return 42;}uint32 PLUGIN_API release()override{return 41;}
struct Application:IHostApplication{
 IMPL(IHostApplication)
 tresult PLUGIN_API getName(String128 str)override{memcpy(str,u"Fugavia",16);return kResultOk;}
 tresult PLUGIN_API createInstance(TUID,TUID,void**o)override{*o=nullptr;return kNoInterface;}
};
struct Events:IEventList{
 IMPL(IEventList)
 vector<Event> items;
 int32 PLUGIN_API getEventCount()override{return (int)items.size();}
 tresult PLUGIN_API getEvent(int32 i,Event&e)override{if(i<0||i>=getEventCount())return kResultFalse;e=items[i];return kResultOk;}
 tresult PLUGIN_API addEvent(Event&e)override{items.push_back(e);return kResultOk;}
};
struct Queue:IParamValueQueue{
 IMPL(IParamValueQueue)
 ParamID id;ParamValue v;
 ParamID PLUGIN_API getParameterId()override{return id;}
 int32 PLUGIN_API getPointCount()override{return 1;}
 tresult PLUGIN_API getPoint(int32 i,int32&offset,ParamValue&val)override{offset=0;val=v;return i==0?kResultOk:kResultFalse;}
 tresult PLUGIN_API addPoint(int32,ParamValue,int32&)override{return kResultFalse;}
};
struct Changes:IParameterChanges{
 IMPL(IParameterChanges)
 vector<Queue> items;
 int32 PLUGIN_API getParameterCount()override{return (int)items.size();}
 IParamValueQueue* PLUGIN_API getParameterData(int32 i)override{return i>=0&&i<getParameterCount()?&items[i]:nullptr;}
 IParamValueQueue* PLUGIN_API addParameterData(const ParamID&,int32&)override{return nullptr;}
};
struct VstDevice:Stereo{
 Application app;
 IPluginFactory* factory=nullptr;IComponent* comp=nullptr;IAudioProcessor* processor=nullptr;
 IEditController* ctrl=nullptr;bool separate=false;
 bool (PLUGIN_API *exitLib)()=nullptr;
 VstDevice(HMODULE mod){
  auto initLib=(bool(PLUGIN_API*)())GetProcAddress(mod,"InitDll");
  exitLib=(bool(PLUGIN_API*)())GetProcAddress(mod,"ExitDll");
  check(!initLib||initLib(),"VST3 init");
  auto get=(IPluginFactory*(PLUGIN_API*)())GetProcAddress(mod,"GetPluginFactory");
  check(get&&(factory=get()),"VST3 factory");
  PFactoryInfo fi{};factory->getFactoryInfo(&fi);vendor=fi.vendor;
  for(int j=0;j<factory->countClasses()&&j<1000;j++){
   PClassInfo ci{};if(factory->getClassInfo(j,&ci)!=kResultOk||strcmp(ci.category,kVstAudioEffectClass))continue;
   if(factory->createInstance(ci.cid,IComponent_iid,(void**)&comp)==kResultOk&&comp){name=ci.name;break;}
  }
  check(comp&&comp->initialize(&app)==kResultOk,"VST3 component");
  check(comp->queryInterface(IAudioProcessor_iid,(void**)&processor)==kResultOk&&processor,"VST3 processor");
  check(processor->canProcessSampleSize(kSample32)==kResultOk,"VST3 float32 unsupported");
  comp->queryInterface(IEditController_iid,(void**)&ctrl);
  TUID cid{};
  if(!ctrl&&comp->getControllerClassId(cid)==kResultOk&&factory->createInstance(cid,IEditController_iid,(void**)&ctrl)==kResultOk&&ctrl){
   separate=true;
   if(ctrl->initialize(&app)!=kResultOk){ctrl->release();ctrl=nullptr;}
  }
  if(ctrl)for(int32 i=0;i<ctrl->getParameterCount()&&params.size()<1024&&i<8192;i++){
   ParameterInfo pi{};
   if(ctrl->getParameterInfo(i,pi)!=kResultOk||pi.flags&(ParameterInfo::kIsReadOnly|ParameterInfo::kIsHidden))continue;
   params.push_back({pi.id,utf8(pi.title),0,1,ctrl->getParamNormalized(pi.id),pi.stepCount>0?1./pi.stepCount:0.});
  }
  ins=comp->getBusCount(kAudio,kInput);outs=comp->getBusCount(kAudio,kOutput);
  check(outs>0&&ins>=0,"VST3 buses");
  BusInfo info{};
  if(ins){comp->getBusInfo(kAudio,kInput,0,info);ins=info.channelCount;}
  comp->getBusInfo(kAudio,kOutput,0,info);outs=info.channelCount;
  check(ins>=0&&ins<=2&&outs>0&&outs<=2,"VST3 mono/stereo only");
  instrument=ins==0;
  SpeakerArrangement in=ins==1?SpeakerArr::kMono:SpeakerArr::kStereo,outputA=outs==1?SpeakerArr::kMono:SpeakerArr::kStereo;
  processor->setBusArrangements(ins?&in:nullptr,ins?1:0,&outputA,1);
  if(ins)comp->activateBus(kAudio,kInput,0,true);
  comp->activateBus(kAudio,kOutput,0,true);
  if(comp->getBusCount(kEvent,kInput))comp->activateBus(kEvent,kInput,0,true);
  ProcessSetup setup{kRealtime,kSample32,B,F};
  check(processor->setupProcessing(setup)==kResultOk&&comp->setActive(true)==kResultOk,"VST3 setup");
  processor->setProcessing(true);latency=processor->getLatencySamples();
 }
 ~VstDevice(){
  processor->setProcessing(false);comp->setActive(false);
  if(ctrl){if(separate)ctrl->terminate();ctrl->release();}
  processor->release();comp->terminate();comp->release();factory->release();if(exitLib)exitLib();
 }
 void run(float*x,float*y,unsigned n,const Note*ev,int ne,const Control*p,int np,long long at,double bpm)override{
  before(x,n);Changes ch;Events events;
  ch.items.resize(np);for(int i=0;i<np;i++){ch.items[i].id=p[i].id;ch.items[i].v=p[i].value;}
  for(int j=0;j<ne;j++){
   auto v=ev[j];if(v.type==2)continue;
   Event e{};e.sampleOffset=v.pos;
   if(v.type==1){e.type=Event::kNoteOnEvent;e.noteOn.pitch=v.key;e.noteOn.velocity=v.value/127.f;e.noteOn.noteId=-1;}
   else{e.type=Event::kNoteOffEvent;e.noteOff.pitch=v.key;e.noteOff.noteId=-1;}
   events.items.push_back(e);
  }
  ProcessData data;ProcessContext ctx{};ctx.state=ProcessContext::kPlaying|ProcessContext::kTempoValid;ctx.sampleRate=F;ctx.projectTimeSamples=at;ctx.tempo=bpm;
  AudioBusBuffers in,outputB;in.channelBuffers32=input;in.numChannels=ins;outputB.channelBuffers32=output;outputB.numChannels=outs;
  data.numSamples=n;data.symbolicSampleSize=kSample32;data.processMode=kRealtime;
  data.numInputs=ins?1:0;data.inputs=ins?&in:nullptr;data.numOutputs=1;data.outputs=&outputB;
  data.inputParameterChanges=&ch;data.inputEvents=&events;data.processContext=&ctx;
  check(processor->process(data)==kResultOk,"VST3 process");after(y,n);
 }
};
int wmain(int argc,wchar_t**argv){
 SetErrorMode(SEM_FAILCRITICALERRORS|SEM_NOGPFAULTERRORBOX|SEM_NOOPENFILEERRORBOX);
 SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
 _setmode(_fileno(stdin),_O_BINARY);_setmode(_fileno(stdout),_O_BINARY);
 out=_fdopen(_dup(_fileno(stdout)),"wb");freopen("NUL","w",stdout);
 try{
  check(argc==3,"usage: fugavia-host FORMAT PATH");Device*dev=nullptr;HMODULE mod=nullptr;
  if(!wcscmp(argv[1],L"sf2"))dev=new Font(argv[2]);
  else{
   mod=LoadLibraryExW(argv[2],nullptr,LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR|LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);check(mod,"LoadLibrary x64");
   if(!wcscmp(argv[1],L"clap")){
    static char path[131072];WideCharToMultiByte(CP_UTF8,0,argv[2],-1,path,sizeof(path),nullptr,nullptr);
    dev=new Clap(mod,path);
   }else if(!wcscmp(argv[1],L"vst3"))dev=new VstDevice(mod);
  }
  check(dev,"format");dev->report();
  uint32_t n,ne,np;int64_t at;double bpm;
  while(fread(&n,4,1,stdin)==1){
   check(fread(&ne,4,1,stdin)&&fread(&np,4,1,stdin)&&fread(&at,8,1,stdin)&&fread(&bpm,8,1,stdin),"header");
   check(n>0&&n<=F*120&&ne<=1000000&&np<=1024,"size");
   vector<Note> notes(ne);vector<Control>par(np);vector<float>x(2*n),y(2*n);
   check(fread(notes.data(),sizeof(Note),ne,stdin)==ne&&fread(par.data(),sizeof(Control),np,stdin)==np&&fread(x.data(),8,n,stdin)==n,"input");
   int current=0;
   for(unsigned k=0;k<n;k+=B){
    int begin=current;unsigned len=std::min(n-k,(unsigned)B);
    while(current<ne&&notes[current].pos<k+len){notes[current].pos-=k;current++;}
    dev->run(&x[k*2],&y[k*2],len,current>begin?&notes[begin]:nullptr,current-begin,par.data(),k?0:np,at+k,bpm);
   }
   for(auto&v:y)if(!std::isfinite(v))v=0;else v=std::clamp(v,-16.f,16.f);
   if(fwrite(y.data(),8,n,out)!=n||fflush(out))break;
  }
  delete dev;if(mod)FreeLibrary(mod);return 0;
 }catch(const std::exception&e){fprintf(stderr,"%s\n",e.what());return 2;}
}
