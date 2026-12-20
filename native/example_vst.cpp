// Original single-bus VST3 gain diagnostic. Gain fixed at -6.0206 dB.
#include <cstring>
#include "pluginterfaces/vst/ivstaudioprocessor.h"
using namespace Steinberg;
using namespace Steinberg::Vst;
#define OK(name,args) tresult PLUGIN_API name args override{return kResultOk;}
struct Half: IComponent, IAudioProcessor{
 int refs=1;
 uint32 PLUGIN_API addRef()override{return ++refs;}
 uint32 PLUGIN_API release()override{auto r=--refs;if(!r)delete this;return r;}
 tresult PLUGIN_API queryInterface(const TUID id,void**obj)override{
  *obj=nullptr;
  if(!memcmp(id,IComponent_iid,16)||!memcmp(id,FUnknown_iid,16))*obj=static_cast<IComponent*>(this);
  if(!memcmp(id,IAudioProcessor_iid,16))*obj=static_cast<IAudioProcessor*>(this);
  if(!*obj)return kNoInterface;addRef();return kResultOk;
 }
 OK(initialize,(FUnknown*)) OK(terminate,())
 tresult PLUGIN_API getControllerClassId(TUID)override{return kResultFalse;}
 OK(setIoMode,(IoMode))
 int32 PLUGIN_API getBusCount(MediaType t,BusDirection)override{return t==kAudio;}
 tresult PLUGIN_API getBusInfo(MediaType t,BusDirection dir,int32,BusInfo&b)override{
  b={};b.mediaType=t;b.direction=dir;b.channelCount=2;b.flags=BusInfo::kDefaultActive;return kResultOk;
 }
 tresult PLUGIN_API getRoutingInfo(RoutingInfo&,RoutingInfo&)override{return kNotImplemented;}
 OK(activateBus,(MediaType,BusDirection,int32,TBool)) OK(setActive,(TBool))
 OK(getState,(IBStream*)) OK(setState,(IBStream*))
 OK(setBusArrangements,(SpeakerArrangement*,int32,SpeakerArrangement*,int32))
 tresult PLUGIN_API getBusArrangement(BusDirection,int32,SpeakerArrangement&r)override{r=SpeakerArr::kStereo;return kResultOk;}
 tresult PLUGIN_API canProcessSampleSize(int32 i)override{return i==kSample32?kResultOk:kResultFalse;}
 uint32 PLUGIN_API getLatencySamples()override{return 0;}
 uint32 PLUGIN_API getTailSamples()override{return 0;}
 OK(setupProcessing,(ProcessSetup&)) OK(setProcessing,(TBool))
 tresult PLUGIN_API process(ProcessData&d)override{
  for(int c=0;c<2;c++)for(int j=0;j<d.numSamples;j++)d.outputs[0].channelBuffers32[c][j]=.5f*d.inputs[0].channelBuffers32[c][j];return kResultOk;
 }
};
struct Factory:IPluginFactory{
 uint32 PLUGIN_API addRef()override{return 2;}
 uint32 PLUGIN_API release()override{return 1;}
 tresult PLUGIN_API queryInterface(const TUID id,void**obj)override{
  *obj=nullptr;if(memcmp(id,IPluginFactory_iid,16)&&memcmp(id,FUnknown_iid,16))return kNoInterface;
  *obj=this;return kResultOk;
 }
 tresult PLUGIN_API getFactoryInfo(PFactoryInfo*p)override{*p={};strcpy(p->vendor,"Fugavia");return kResultOk;}
 int32 PLUGIN_API countClasses()override{return 1;}
 tresult PLUGIN_API getClassInfo(int32 i,PClassInfo*p)override{
  if(i)return kResultFalse;
  *p={};memcpy(p->cid,"fugavia-example1",16);strcpy(p->category,kVstAudioEffectClass);strcpy(p->name,"Half Gain");p->cardinality=PClassInfo::kManyInstances;return kResultOk;
 }
 tresult PLUGIN_API createInstance(FIDString cid,FIDString iid,void**obj)override{
  auto h=new Half();auto r=h->queryInterface(iid,obj);h->release();return r;
 }
};
extern "C" __declspec(dllexport) IPluginFactory* PLUGIN_API GetPluginFactory(){static Factory f;return &f;}
extern "C" __declspec(dllexport) bool PLUGIN_API InitDll(){return true;}
extern "C" __declspec(dllexport) bool PLUGIN_API ExitDll(){return true;}
