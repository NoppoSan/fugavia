// Minimal CLAP instrument and effect, built separately. Original Fugavia test devices.
#include <clap/entry.h>
#include <clap/factory/plugin-factory.h>
#include <clap/plugin.h>
#include <clap/plugin-features.h>
#include <clap/host.h>
#include <clap/ext/audio-ports.h>
#include <clap/ext/latency.h>
#include <clap/ext/note-ports.h>
#include <clap/ext/params.h>
#include <cstring>
#include <cmath>
#include <cstdio>
#include <algorithm>
#ifdef SYNTH
constexpr bool synth=true;
#else
constexpr bool synth=false;
#endif
static const char* features[]={synth?CLAP_PLUGIN_FEATURE_INSTRUMENT:CLAP_PLUGIN_FEATURE_AUDIO_EFFECT,nullptr};
static const clap_plugin_descriptor_t desc={CLAP_VERSION,synth?"fugavia.arc":"fugavia.trim",synth?"Arc Organ":"Trim", "Fugavia", "", "", "", "1", "",features};
using P=const clap_plugin_t*;
struct Player{
 clap_plugin_t plugin;double rate,level=.5,phase[128]{},amp[128]{},target[128]{};
};
static Player&self(P p){return *(Player*)p->plugin_data;}
static bool yes(P){return true;}
static void noop(P){}
static void destroy(P p){delete &self(p);}
static bool activate(P p,double rate,uint32_t,uint32_t){self(p).rate=rate;return true;}
static void reset(P p){for(double &v:self(p).amp)v=0;for(double &v:self(p).target)v=0;}
static uint32_t ports(P,bool input){return synth&&input?0:1;}
static bool port(P,uint32_t i,bool,clap_audio_port_info_t*out){
 if(i)return false;
 *out={};out->id=0;strcpy(out->name,"Main");out->flags=CLAP_AUDIO_PORT_IS_MAIN;out->channel_count=2;out->port_type=CLAP_PORT_STEREO;out->in_place_pair=CLAP_INVALID_ID;return true;
}
static uint32_t notes(P,bool input){return synth&&input?1:0;}
static bool note(P,uint32_t,bool,clap_note_port_info_t*out){*out={};strcpy(out->name,"Keys");out->supported_dialects=out->preferred_dialect=CLAP_NOTE_DIALECT_CLAP;return true;}
static uint32_t one(P){return 1;}
static bool param(P,uint32_t i,clap_param_info_t*v){
 if(i)return false;
 *v={};v->id=7;v->flags=CLAP_PARAM_IS_AUTOMATABLE;strcpy(v->name,synth?"Brilliance":"Gain");v->min_value=0;v->max_value=synth?1.:2.;v->default_value=.5;return true;
}
static bool value(P p,clap_id,double*v){*v=self(p).level;return true;}
static bool label(P,clap_id,double v,char*txt,uint32_t len){snprintf(txt,len,"%.3f",v);return true;}
static bool convert(P,clap_id,const char*,double*){return false;}
static void apply(Player&s,const clap_event_header_t*e){
 if(e->type==CLAP_EVENT_PARAM_VALUE)s.level=((const clap_event_param_value_t*)e)->value;
 else if(e->type==CLAP_EVENT_NOTE_ON||e->type==CLAP_EVENT_NOTE_OFF){
  auto a=(const clap_event_note_t*)e;
  if(a->key>=0&&a->key<128)s.target[a->key]=e->type==CLAP_EVENT_NOTE_ON?a->velocity:0;
 }
}
static void flush(P p,const clap_input_events_t*e,const clap_output_events_t*){for(unsigned i=0;i<e->size(e);i++)apply(self(p),e->get(e,i));}
static const void* ext(P,const char*id){
 static const clap_plugin_audio_ports_t a={ports,port};
 static const clap_plugin_note_ports_t n={notes,note};
 static const clap_plugin_params_t b={one,param,value,label,convert,flush};
 if(!strcmp(id,CLAP_EXT_AUDIO_PORTS))return &a;
 if(!strcmp(id,CLAP_EXT_NOTE_PORTS))return &n;
 if(!strcmp(id,CLAP_EXT_PARAMS))return &b;return nullptr;
}
static clap_process_status process(P p,const clap_process_t*b){
 auto&s=self(p);auto e=b->in_events;auto d=b->audio_outputs[0].data32;
 unsigned next=0;
 for(unsigned i=0;i<b->frames_count;i++){
  while(next<e->size(e)&&e->get(e,next)->time<=i)apply(s,e->get(e,next++));
  if(!synth){for(int c=0;c<2;c++)d[c][i]=s.level*b->audio_inputs[0].data32[c][i];continue;}
  double mix=0;
  for(int k=0;k<128;k++)if(s.target[k]>0||s.amp[k]>1e-6){
   auto &a=s.amp[k];auto &t=s.phase[k];a+=(s.target[k]-a)*(s.target[k]>.0?.005:.00048);
   double w=6.283185307*440*exp2((k-69)/12.)/s.rate;
   mix+=a*.18*(sin(t)+s.level*(.5*sin(t*2)+.29*sin(t*3)+.12*sin(t*4)));
   t+=w;
  }
  d[0][i]=d[1][i]=mix;
 }
 return CLAP_PROCESS_CONTINUE;
}
using Factory=const clap_plugin_factory_t*;
static uint32_t count(Factory){return 1;}
static const clap_plugin_descriptor_t* get(Factory,uint32_t i){return i?nullptr:&desc;}
static P create(Factory,const clap_host_t*,const char*id){
 if(strcmp(id,desc.id))return nullptr;
 auto a=new Player{};a->plugin={&desc,a,yes,destroy,activate,noop,yes,noop,reset,process,ext,noop};return &a->plugin;
}
static const void* factory(const char*id){static clap_plugin_factory_t f={count,get,create};return !strcmp(id,CLAP_PLUGIN_FACTORY_ID)?&f:nullptr;}
static bool init(const char*){return true;}
static void deinit(){}
extern "C" CLAP_EXPORT const clap_plugin_entry_t clap_entry={CLAP_VERSION,init,deinit,factory};
