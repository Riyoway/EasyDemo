// Windows hardware-only Direct2D fixture with a single, custom-drawn surface.
// Keep it fully transparent, click-through and non-activating. DWM still
// composites this HWND so the test exercises actual Windows Graphics Capture.
#define NOMINMAX
#include <windows.h>
#include <windowsx.h>
#include <d2d1.h>
#include <dwrite.h>
#include <algorithm>
#include <cmath>
#include <string>
#include <vector>
#include <wrl/client.h>

#pragma comment(lib,"user32")
#pragma comment(lib,"d2d1")
#pragma comment(lib,"dwrite")
using Microsoft::WRL::ComPtr;
using namespace D2D1;
constexpr int W = 1440, H = 810;
constexpr float scale = W / 960.f;
constexpr unsigned panel = 0x1B1C20, ink = 0xF6F6F7, muted = 0xA9AAB3;
constexpr unsigned edge = 0x36373D, accent = 0xFFD297;
ComPtr<ID2D1Factory> factory;
ComPtr<ID2D1HwndRenderTarget> canvas;
ComPtr<IDWriteFactory> fonts;
ComPtr<ID2D1SolidColorBrush> brush;
int palette = 0, hover = -1;
float altitude = .38f;
bool dragging = false, preview = false;

struct Palette {
    const wchar_t *name;
    unsigned zenith, middle, light, haze, rock, water;
};
const Palette palettes[] = {
    {L"Apricot", 0x271C45,0xC75166,0xFFB051,0xFFE099,0x60233D,0xF67A50},
    {L"Indigo",  0x0A103B,0x4850CA,0xD38CF1,0xFFC5A1,0x292359,0x7166D8},
    {L"Spruce",  0x061F32,0x146B7B,0x66D6BA,0xFFF3AF,0x0E4350,0x2B928E}
};

void ok(HRESULT hr) {
    if (FAILED(hr)) ExitProcess(static_cast<UINT>(hr));
}
void tint(unsigned c) { brush->SetColor(ColorF(c)); }
void box(float x,float y,float w,float h,unsigned c,float r=0) {
    tint(c);
    canvas->FillRoundedRectangle(RoundedRect(RectF(x,y,x+w,y+h),r,r),brush.Get());
}
void disk(float x,float y,float radius,unsigned c) {
    tint(c);
    canvas->FillEllipse(Ellipse(Point2F(x,y),radius,radius),brush.Get());
}
void line(float x,float y,float x2,float y2,unsigned c,float width=1.4f) {
    tint(c);
    canvas->DrawLine(Point2F(x,y),Point2F(x2,y2),brush.Get(),width);
}
void label(const std::wstring &s,float x,float y,float size,unsigned c,bool bold=false) {
    ComPtr<IDWriteTextFormat> font;
    ok(fonts->CreateTextFormat(L"Segoe UI",nullptr,bold ? DWRITE_FONT_WEIGHT_SEMI_BOLD :
        DWRITE_FONT_WEIGHT_NORMAL,DWRITE_FONT_STYLE_NORMAL,DWRITE_FONT_STRETCH_NORMAL,
        size,L"en-US",&font));
    tint(c);
    canvas->DrawText(s.data(),static_cast<UINT32>(s.size()),font.Get(),
                     RectF(x,y,960,y+2*size),brush.Get());
}

float saturate(float x) { return std::clamp(x,0.f,1.f); }
unsigned blend(unsigned a, unsigned b, float amount) {
    unsigned out = 0;
    float f = saturate(amount);
    for (int shift : {0,8,16}) {
        float start = float((a>>shift) & 255), end = float((b>>shift) & 255);
        out |= unsigned(start + f*(end-start) + .5f)<<shift;
    }
    return out;
}
float randomAt(unsigned x, unsigned y) {
    unsigned v = x*3266489917u + y*2246822519u;
    v = (v ^ (v>>16))*2654435761u;
    return float((v ^ (v>>15)) & 65535)/65535.f;
}
float ridge(float x, int layer) {
    float sum = 0, amplitude = .117f;
    for (int frequency=5; frequency<=1280; frequency*=2) {
        float u = frequency*x;
        auto k = unsigned(u);
        float f = u-k;
        unsigned seed = 37*layer+frequency;
        sum += amplitude*((1-f)*randomAt(k,seed)+f*randomAt(k+1,seed)-.5f);
        amplitude *= .59f;
    }
    return sum;
}

// Cache the sky and the transparent mountain/lake layers separately. The sun
// can travel continuously behind the ridges without rebuilding the landscape.
struct Landscape {
    ComPtr<ID2D1Bitmap> sky, terrain;
    ComPtr<ID2D1RadialGradientBrush> halo;
};
Landscape scenes[3];

void prepare(Landscape &scene, const Palette &p) {
    constexpr int width=1080, height=720;
    std::vector<unsigned> sky(width*height), land(width*height);
    for(int i=0; i<width; ++i) {
        float x=float(i)/width, dx=x-.59f;
        float hills[6];
        for(int k=0; k<6; ++k) {
            float side = k%2 ? x : 1-x;
            hills[k] = .52f + .041f*k + ridge(x,k) - .32f*side*side*side;
        }
        float cliff = .92f - 1.35f*std::pow(std::abs(x-.56f),1.8f) + ridge(x,7);
        float foreground = .987f-.66f*x*x*x+ridge(x,8);
        float trees = .025f*randomAt(i/4,1)+.012f*randomAt(i,2);
        for(int j=0; j<height; ++j) {
            float y=float(j)/height;
            float grain = randomAt(i,j);
            unsigned color = y<.34f ? blend(p.zenith,p.middle,y/.34f) :
                blend(p.middle,p.light,(y-.34f)/.24f);
            color = blend(color,p.haze,.9f*std::exp(-11*dx*dx-20*(y-.54f)*(y-.54f)));
            if (grain>.9989f && y<.28f) color=blend(color,0xffffff,.75f-2*y);
            sky[j*width+i] = 0xff000000 | blend(color,grain>.5f?0xffffff:0, .042f*std::abs(grain-.5f));

            unsigned terrain=0;
            if (y<.682f) {
                for(int k=0; k<6; ++k) {
                    if (y<hills[k]) continue;
                    float fog = (1.f-.155f*k)*(.32f+.64f*saturate((y-hills[k])*9));
                    unsigned stone = blend(p.rock,0x080D1C,k*.16f);
                    terrain = blend(stone,p.light,fog);
                }
            } else {
                float depth=(y-.682f)/.318f;
                float ripple=randomAt(i/17,j);
                terrain=blend(p.water,0x080E1B,.13f+.84f*depth+.13f*(ripple-.5f));
                float glint=std::exp(-std::abs(dx)*24)*(1-depth);
                terrain=blend(terrain,p.haze,glint*(.5f+randomAt(i/12,j)*1.65f));
                if (depth<.22f && std::abs(dx)>.07f+.94f*depth+.02f*ripple)
                    terrain=blend(p.rock,0x0C1121,.48f);
            }
            if(y>cliff-trees) terrain=blend(0x080A12,p.rock,.18f*(1-y));
            if(y>foreground-trees) terrain=0x050810;
            if(terrain) land[j*width+i]=0xff000000 | blend(terrain,grain>.5f?0xffffff:0,.044f*std::abs(grain-.5f));
        }
    }
    auto props=BitmapProperties(PixelFormat(DXGI_FORMAT_B8G8R8A8_UNORM,D2D1_ALPHA_MODE_PREMULTIPLIED));
    ok(canvas->CreateBitmap(SizeU(width,height),sky.data(),width*4,props,&scene.sky));
    ok(canvas->CreateBitmap(SizeU(width,height),land.data(),width*4,props,&scene.terrain));
    D2D1_GRADIENT_STOP stops[]={{0,ColorF(p.haze,.88f)},{.4f,ColorF(p.light,.45f)},{1,ColorF(p.light,0)}};
    ComPtr<ID2D1GradientStopCollection> gradient;
    ok(canvas->CreateGradientStopCollection(stops,3,&gradient));
    ok(canvas->CreateRadialGradientBrush(RadialGradientBrushProperties(Point2F(),Point2F(),1,1),
                                         gradient.Get(),&scene.halo));
}

void landscape(int index,float x,float y,float w,float sun) {
    float h=w/1.5f;
    auto area=RectF(x,y,x+w,y+h);
    auto &scene=scenes[index];
    canvas->PushAxisAlignedClip(area,D2D1_ANTIALIAS_MODE_ALIASED);
    canvas->DrawBitmap(scene.sky.Get(),area);
    auto center=Point2F(x+.59f*w,y+h*(.55f-.362f*sun));
    scene.halo->SetCenter(center);
    scene.halo->SetRadiusX(h*.41f);
    scene.halo->SetRadiusY(h*.41f);
    canvas->FillRectangle(area,scene.halo.Get());
    disk(center.x,center.y,h*.112f,0xFFF7D7);
    canvas->DrawBitmap(scene.terrain.Get(),area);
    canvas->PopAxisAlignedClip();
}

void render(){
    canvas->BeginDraw();
    canvas->Clear(ColorF(0x101114));
    box(0,0,960,56,panel);
    disk(33,28,11,accent);
    box(19,28,28,12,panel);
    for(int j=0;j<3;++j) box(20.f+3*j,29.f+4*j,26.f-6*j,2,accent,1);
    label(L"Solstice",56,13,21,ink,true);
    box(155,17,1,22,edge);
    label(L"Landscapes",176,18,14,muted);
    line(267,22,272,28,muted);
    line(272,28,267,34,muted);
    label(L"Alpine dusk",287,18,14,ink,true);
    box(818,11,122,34,hover==4?0xFFE4C5:accent,8);
    for(int i : {-1,1}) for(int j : {-1,1}) {
        float x=840.f+6*i,y=28.f+6*j;
        line(x,y,x-4*i,y,panel);
        line(x,y,x,y-4*j,panel);
    }
    label(preview?L"Edit scene":L"Preview",858,17,14,panel,true);
    box(0,55,960,1,edge);
    if(preview) {
        landscape(palette,138,70,684,altitude);
        ok(canvas->EndDraw());
        return;
    }
    for(int y=70;y<540;y+=16) for(int x=10;x<630;x+=16) disk(float(x),float(y),.7f,0x303136);
    box(26,95,582,390,0x08080A,2);
    landscape(palette,28,96,578,altitude);
    label(L"Alpine dusk",28,500,13,muted,true);
    label(L"3 : 2     /     1080 \u00d7 720 px",455,500,13,muted);

    box(636,56,324,484,panel);
    box(636,56,1,484,edge);
    label(L"Scene",658,73,22,ink,true);
    for(int i=0;i<3;i++) {
        float y=84.f+i*6, x=i==1?921.f:931.f;
        line(917,y,936,y,muted);
        disk(x,y,2.6f,ink);
    }
    label(L"Color palette",658,120,15,ink,true);
    for(int i=0;i<3;i++) {
        float y=154.f+55*i;
        bool active=palette==i;
        unsigned border=active?accent:hover==i?0x65666E:edge;
        box(657,y,282,48,border,9);
        box(658.3f,y+1.3f,279.4f,45.4f,active?0x352E27:hover==i?0x303137:0x232429,8);
        landscape(i,667,y+9,45,.58f);
        label(palettes[i].name,726,y+13,15,active?accent:ink,true);
        if(active) {
            disk(917,y+24,9,accent);
            line(913,y+24,916,y+27,panel,1.7f);
            line(916,y+27,921,y+21,panel,1.7f);
        } else {
            tint(0x777882);
            canvas->DrawEllipse(Ellipse(Point2F(917,y+24),7,7),brush.Get(),1.3f);
        }
    }
    box(658,333,280,1,edge);
    label(L"Sun height",658,353,15,ink,true);
    box(881,350,57,27,0x2C2D32,6);
    label(std::to_wstring(int(altitude*100+.5f))+L"%",895,353,14,accent,true);
    float knob=666+264*altitude;
    box(666,402,264,4,0x41434C,2);
    box(666,402,knob-666,4,accent,2);
    for(int i=0;i<=10;i++) box(666.f+i*26.4f,417,1,i%5?3.f:6.f,0x64656D);
    if(dragging || hover==3) disk(knob,404,14,0x806349);
    disk(knob,404,8,accent);
    disk(knob,404,3,panel);
    box(658,474,280,1,edge);
    for(int i=0;i<2;++i) {
        float x=658.f+i*31;
        box(x,494,25,22,edge,5);
        label(i?L"\u2192":L"\u2190",x+5,494,14,ink);
    }
    label(L"Switch palette",726,495,13,muted);
    ok(canvas->EndDraw());
}

int hit(int x,int y) {
    if(x>=818 && x<940 && y>=11 && y<45) return 4;
    if(preview) return -1;
    if(x>=657 && x<939 && y>=154 && y<319 && (y-154)%55<48) return (y-154)/55;
    if(x>=650 && x<945 && y>=382 && y<428) return 3;
    return -1;
}
LRESULT CALLBACK proc(HWND h,UINT msg,WPARAM wp,LPARAM lp) {
    int x=int(GET_X_LPARAM(lp)/scale), y=int(GET_Y_LPARAM(lp)/scale);
    switch(msg){
    case WM_WINDOWPOSCHANGING: {
        auto p=reinterpret_cast<WINDOWPOS*>(lp);
        p->x=p->y=0;
        p->flags |= SWP_NOACTIVATE;
        break;
    }
    case WM_PRINT: case WM_PRINTCLIENT: return 0;
    case WM_MOUSEACTIVATE: return MA_NOACTIVATE;
    case WM_LBUTTONDOWN:
        hover=hit(x,y);
        dragging=hover==3;
        if(hover==4) preview=!preview;
        if(hover>=0 && hover<3) palette=hover;
        render();
        return 0;
    case WM_MOUSEMOVE:
        hover=hit(x,y);
        if(dragging && (wp & MK_LBUTTON)) altitude=std::clamp((x-666)/264.f,0.f,1.f);
        render();
        return 0;
    case WM_LBUTTONUP:
        dragging=false;
        render();
        return 0;
    case WM_KEYDOWN:
        if(!preview && (lp & (1<<24))){
            int scan=(lp>>16)&255;
            if(wp==VK_RIGHT && scan==0x4d) palette=(palette+1)%3;
            if(wp==VK_LEFT && scan==0x4b) palette=(palette+2)%3;
            render();
        }
        return 0;
    case WM_PAINT: {
        PAINTSTRUCT ps;
        BeginPaint(h,&ps);
        if(canvas) render();
        EndPaint(h,&ps);
        return 0;
    }
    case WM_TIMER:
        if(wp==2) DestroyWindow(h);
        else render();
        return 0;
    case WM_DESTROY: PostQuitMessage(0); return 0;
    }
    return DefWindowProcW(h,msg,wp,lp);
}
int WINAPI wWinMain(HINSTANCE instance,HINSTANCE,PWSTR,int){
    SetThreadDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
    WNDCLASSW cls{};
    cls.hInstance=instance;
    cls.lpfnWndProc=proc;
    cls.lpszClassName=L"EasyDemoDirect2DFixture";
    if(!RegisterClassW(&cls)) return 2;
    HWND hwnd=CreateWindowExW(WS_EX_LAYERED|WS_EX_TRANSPARENT|WS_EX_NOACTIVATE|WS_EX_TOOLWINDOW,cls.lpszClassName,
        L"Solstice GPU fixture",WS_POPUP,-20000,-20000,W,H,nullptr,nullptr,instance,nullptr);
    if(!hwnd) return 3;
    ok(D2D1CreateFactory(D2D1_FACTORY_TYPE_SINGLE_THREADED, factory.GetAddressOf()));
    ok(factory->CreateHwndRenderTarget(RenderTargetProperties(D2D1_RENDER_TARGET_TYPE_HARDWARE,
        PixelFormat(),96*scale,96*scale),HwndRenderTargetProperties(hwnd,SizeU(W,H)),&canvas));
    ok(canvas->CreateSolidColorBrush(ColorF(ink),&brush));
    ok(DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED,__uuidof(IDWriteFactory),
        reinterpret_cast<IUnknown**>(fonts.GetAddressOf())));
    for(int i=0;i<3;i++) prepare(scenes[i],palettes[i]);
    if(!SetLayeredWindowAttributes(hwnd,0,0,LWA_ALPHA)) return 8;
    SetWindowPos(hwnd,HWND_BOTTOM,0,0,W,H,SWP_SHOWWINDOW|SWP_NOACTIVATE);
    SetTimer(hwnd,1,40,nullptr);
    SetTimer(hwnd,2,60000,nullptr);
    MSG m;
    while(GetMessageW(&m,nullptr,0,0)>0) {
        TranslateMessage(&m);
        DispatchMessageW(&m);
    }
    return 0;
}
