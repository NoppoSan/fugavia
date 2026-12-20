// Fugavia DSP. Interleaved stereo float32. Each session owns its filter state.
#include <math.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#define API extern "C" __declspec(dllexport)
static constexpr double sr=44100.,pi=3.141592653589793;
static float sane(float z){return isfinite(z)?fminf(32,fmaxf(-32,z)):0;}
API int fv_abi(){return 3;}
API float fv_sum(float *mix, const float* src, int frames){
    float peak=0;
    for(int k=0;k<2*frames;++k){float v=sane(src[k]); mix[k]+=v;peak=fmaxf(peak,fabsf(v));}
    return peak;
}
API void fv_master(float *x,int frames,float gain){
    for(int i=0;i<frames*2;i++){
        float v=sane(x[i]*gain);
        x[i]=fabsf(v)>.902f?copysignf(.902f+.096f*tanhf((fabsf(v)-.902f)/.096f),v):v;
    }
}
API void fv_gain(float *x,int n,float a,float b,float g){
    double fade=fmin((b-a)/3.,sr*.018);
    if(fade<=0)return;
    for(int k=0;k<n;k++){
        double f=fmin((double)k-a,(double)b-k);
        if(f<=0)continue;
        float v=1+(g-1)*fmin(1.,f/fade);x[k*2]*=v;x[k*2+1]*=v;
    }
}
API void fv_pan(float*x,int n,float gain,float pan){
    float l=gain*(pan>0?cos(pan*pi*.5):1),r=gain*(pan<0?cos(pan*pi*.5):1);
    for(int k=0;k<n;k++){x[k*2]*=l;x[k*2+1]*=r;}
}
static double readat(const float *s,int len,double p){
    if(p<0||p>=len-1)return 0;
    int j=(int)p;
    return s[j]+(s[j+1]-s[j])*(p-j);
}
API void fv_voice(float *dst,int count,const float *s,int len,double step,double hz,double offset,double duration,int kind,double attack,double release,int first,int last,int xf){
    for(int k=0;k<count;k++){
        double t=(k+offset)/sr, z=0;
        if(s){
            double p=(k+offset)*step;
            if(last>first+xf+1&&last<=len&&p>=last) p=first+xf+fmod(p-last,last-first-xf);
            z=readat(s,len,p);
            if(xf>0 && p>last-xf && last>first+xf+1){
                double a=(p-last+xf)/xf;
                z=z*(1-a)+a*readat(s,len,first+(p-last+xf));
            }
        }else{
            double w=t*hz*2*pi;
            if(kind==1)z=sin(w*exp(-3*t))*exp(-18*t);
            else if(kind==2)z=(sin(w)+.4*sin(w*2)+.21*sin(w*3.003))*exp(-2*t);
            else{
                z=sin(w)+.25*sin(w*2)+.13*sin(w*3);
                if(kind==3)z=.58*z+.29*sin(w*1.003)+.23*sin(w*.997);
            }
        }
        double tail=fmin(1.,fmax(0.,1-(t-duration)/release));
        dst[k]=(float)(z*fmin(1.,t/attack)*tail*tail);
    }
}
struct Ring {
    float *data; int size,idx; float lp;
    void init(int n){size=n;data=(float*)calloc(size,sizeof(float));}
    float get() const{return data[idx];}
    void push(float y){data[idx]=y;if(++idx==size)idx=0;}
};
struct Biquad {
    double b0,b1,b2,a1,a2,z[2][2];
    void init(double f,double g,bool hp=false){
        double w=2*pi*f/sr,co=cos(w),al=sin(w)/1.55,A=pow(10.,g/40.),d=1+al/A;
        b0=(hp?(1+co)/2:1+al*A)/d;b1=(hp?-(1+co):-2*co)/d;
        b2=(hp?(1+co)/2:1-al*A)/d;a1=-2*co/d;a2=(1-al/A)/d;
    }
    float tick(float x,int c){
        double y=b0*x+z[c][0];z[c][0]=b1*x-a1*y+z[c][1];z[c][1]=b2*x-a2*y;return (float)y;
    }
};
struct Stage {
    int op;float v[5],env;
    Ring buf[18];Biquad eq[3];
    ~Stage(){for(auto &q:buf)free(q.data);}
};
API void fv_free(Stage*s){delete s;}
API Stage* fv_make(int op,float a,float b,float c,float d,float e){
    Stage *s=new Stage{};s->op=op;s->v[0]=a;s->v[1]=b;s->v[2]=c;s->v[3]=d;s->v[4]=e;
    if(op==0){int f[]={130,1000,6700};for(int j=0;j<3;j++)s->eq[j].init(f[j],s->v[j]);}
    if(op==1){
        int lengths[]={1327,1559,1783,1951,2029,2203,2411,2551};
        for(int j=0;j<8;j++){int n=lengths[j];s->buf[j].init(n);s->v[0]=fmax(.1f,a);}
        for(int j=0;j<4;j++)s->buf[j+8].init(157+73*j);
        for(int j=12;j<=13;j++)s->buf[j].init(1+(int)(sr*.001*d));
    }
    if(op==2){int n=(int)(a*sr*.001+.5);s->buf[0].init(n);s->buf[1].init(n);}
    if(op==5)s->eq[0].init(a,0,true);
    return s;
}
API void fv_fx(Stage*s,float *x,int n){
    int op=s->op; auto q=s->buf;float a=s->v[0],b=s->v[1],c=s->v[2],d=s->v[3],e=s->v[4];
    float rr[8]={};
    if(op==1)for(int j=0;j<8;j++)rr[j]=pow(.001,q[j].size/(a*sr));
    float attack=0,release=0,drive=0,makeup=0;
    if(op==3){attack=exp(-1/(c*.001*sr));release=exp(-1/(d*.001*sr));makeup=pow(10.,e/20.);}
    if(op==4)drive=pow(10.,a/20.);
    for(int k=0;k<n;k++,x+=2){
        float l=sane(x[0]),r=sane(x[1]);
        if(op==0){for(int j=0;j<3;j++)if(s->v[j]){l=s->eq[j].tick(l,0);r=s->eq[j].tick(r,1);}}
        else if(op==1){ // Damped, orthogonal feedback-delay network and two allpass diffusers per ear.
            float vl=q[12].get(),vr=q[13].get();q[12].push(l);q[13].push(r);
            float wet[2]={},sum=0,t[8];
            for(int j=0;j<8;j++){
                auto &rj=q[j];rj.lp+=(rj.get()-rj.lp)*(1-b*.0095f);
                t[j]=rj.lp*rr[j];sum+=t[j];
                wet[j%2]+=rj.get()*(j&2?-.36f:.36f);
            }
            for(int j=0;j<8;j++)q[j].push(t[j]-sum*.25f+((j%2?vr:vl)*.36f+(j%2?vl:vr)*.14f)*(j&4?-.8f:1));
            for(int j=0;j<4;j++){auto &ap=q[j+8];float a0=wet[j%2],o=ap.get()-.54f*a0;ap.push(a0+.54f*o);wet[j%2]=o;}
            l+=(wet[0]-l)*c*.01f;r+=(wet[1]-r)*c*.01f;
        }else if(op==2){
            float dl=q[0].get(),dr=q[1].get();q[0].push(l+dr*b*.01f);q[1].push(r+dl*b*.01f);
            l+=(dl-l)*c*.01f;r+=(dr-r)*c*.01f;
        }else if(op==3){
            float z=fmaxf(fabsf(l),fabsf(r));
            s->env=z+(s->env-z)*(z>s->env?attack:release);
            float g=makeup*powf(10,-fmaxf(0,20*log10f(s->env+1e-8f)-a)*(1-1/b)/20);
            l*=g;r*=g;
        }else if(op==4){
            float norm=1/tanhf(drive);
            l+=(tanhf(l*drive)*norm-l)*b*.01f;r+=(tanhf(r*drive)*norm-r)*b*.01f;
        }else if(op==5){l=s->eq[0].tick(l,0);r=s->eq[0].tick(r,1);}
        else if(op==6){float m=(l+r)*.5f,p=(l-r)*a*.005f;l=m+p;r=m-p;}
        x[0]=sane(l);x[1]=sane(r);
    }
}

// Add one pair of split modes to a dry, interleaved resonator. The caller
// supplies the time warp and a single-period sine table with a guard point.
// The envelope advances sample by sample, without recomputing exp per mode.
static inline double fv_cycle(const double* wave,double x){
    // x is in table samples. Use the low bits as a wrapped index.
    int64_t i=(int64_t)x;
    if((double)i>x)--i;
    uint32_t j=(uint32_t)i&65535u;
    return wave[j]+(wave[j+1]-wave[j])*(x-(double)i);
}
API void fv_partial(float* dst,int count,const double* time,const double* rise,int nRise,
                    const double* wave,double step,double strength,
                    double p1,double q1,double w1,double s1,
                    double p2,double q2,double w2,double s2){
    for(int i=0;i<count;++i){
        double d=time[i], g=strength*(i<nRise?rise[i]:1.);
        double a=p1*d+q1,b=p2*d+q2;
        double a1=g*w1,a2=g*w2;
        float l=(float)(dst[2*i]+a1*fv_cycle(wave,a+s1));
        float r=(float)(dst[2*i+1]+a1*fv_cycle(wave,a-s1));
        dst[2*i]=(float)(l+a2*fv_cycle(wave,b+s2));
        dst[2*i+1]=(float)(r+a2*fv_cycle(wave,b-s2));
        strength*=step;
    }
}
