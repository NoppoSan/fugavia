// Shared-mode Windows endpoint. Stdin contains bounded, interleaved float32 blocks.
// Replies contain current padding in project frames. No system volume changes.
#define NOMINMAX
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <initguid.h>
#include <mmdeviceapi.h>
#include <audioclient.h>
#include <cstdio>
#include <io.h>
#include <fcntl.h>
#include <algorithm>
#ifndef AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM
#define AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM 0x80000000
#endif
#ifndef AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY
#define AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY 0x08000000
#endif
static constexpr UINT32 hz=44100;
static bool reply(UINT32 v){return fwrite(&v,4,1,stdout)==1&&fflush(stdout)==0;}
struct Output{
 IMMDeviceEnumerator* e=nullptr;
 IMMDevice* dev=nullptr;
 IAudioClient* client=nullptr;
 IAudioRenderClient* render=nullptr;
 UINT32 size=0;
 bool running=false;
 ~Output(){
  if(running)client->Stop();
  if(render)render->Release();
  if(client)client->Release();
  if(dev)dev->Release();
  if(e)e->Release();
 }
 static void ok(HRESULT hr){if(FAILED(hr))throw hr;}
 void open(){
  ok(CoCreateInstance(CLSID_MMDeviceEnumerator,NULL,CLSCTX_ALL,IID_IMMDeviceEnumerator,(void**)&e));
  ok(e->GetDefaultAudioEndpoint(eRender,eMultimedia,&dev));
  ok(dev->Activate(IID_IAudioClient,CLSCTX_ALL,NULL,(void**)&client));
  WAVEFORMATEX fmt{};
  fmt.wFormatTag=WAVE_FORMAT_IEEE_FLOAT;fmt.nChannels=2;fmt.nSamplesPerSec=hz;fmt.wBitsPerSample=32;
  fmt.nBlockAlign=8;fmt.nAvgBytesPerSec=hz*8;
  ok(client->Initialize(AUDCLNT_SHAREMODE_SHARED,AUDCLNT_STREAMFLAGS_AUTOCONVERTPCM|AUDCLNT_STREAMFLAGS_SRC_DEFAULT_QUALITY,2600000,0,&fmt,NULL));
  ok(client->GetBufferSize(&size));
  ok(client->GetService(IID_IAudioRenderClient,(void**)&render));
 }
 UINT32 count(){UINT32 pad=0;ok(client->GetCurrentPadding(&pad));return pad;}
 void write(float*data,UINT32 len){
  auto deadline=GetTickCount64()+2500;
  while(len){
   UINT32 pad=count();
   if(pad>=size){
    if(GetTickCount64()>deadline)throw (HRESULT)E_FAIL;
    Sleep(3);continue;
   }
   UINT32 n=std::min(len,size-pad);
   BYTE* dst=nullptr;ok(render->GetBuffer(n,&dst));
   memcpy(dst,data,8*n);ok(render->ReleaseBuffer(n,0));data+=2*n;len-=n;
   if(!running){ok(client->Start());running=true;}
  }
 }
};
int main(){
 _setmode(_fileno(stdin),_O_BINARY);_setmode(_fileno(stdout),_O_BINARY);
 SetErrorMode(SEM_FAILCRITICALERRORS|SEM_NOGPFAULTERRORBOX);
 if(FAILED(CoInitializeEx(NULL,COINIT_MULTITHREADED)))return 2;
 int status=0;
 try{
  Output out;out.open();
  static float buf[hz*2];UINT32 n=0;
  if(reply(out.size))while(fread(&n,4,1,stdin)==1){
   if(n>hz||fread(buf,8,n,stdin)!=n)break;
   if(n)out.write(buf,n);
   if(!reply(out.count()))break;
  }
 }catch(HRESULT hr){fprintf(stderr,"WASAPI %08lx\n",(unsigned long)hr);status=3;}
 CoUninitialize();return status;
}
