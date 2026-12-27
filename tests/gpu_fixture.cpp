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
#include <wrl/client.h>

#pragma comment(lib,"user32")
#pragma comment(lib,"d2d1")
#pragma comment(lib,"dwrite")
using Microsoft::WRL::ComPtr;
using namespace D2D1;
constexpr int W=960, H=540;
ComPtr<ID2D1Factory> factory;
ComPtr<ID2D1HwndRenderTarget> canvas;
ComPtr<IDWriteFactory> fonts;
ComPtr<ID2D1SolidColorBrush> brush;
int palette=0;
float altitude=.38f;
bool dragging=false;
const unsigned ink=0x1E292B, paper=0xFAF9F6;
const unsigned colors[3][4]={
    {0xFFCB83,0xF67246,0x853A44,0x331F38},
    {0xBBD9FA,0x7286D7,0x574E94,0x182954},
    {0xD3E6B4,0x72B8A9,0x387474,0x123B43}};
const wchar_t *names[3]={L"Apricot",L"Indigo",L"Spruce"};

void ok(HRESULT hr) { if (FAILED(hr)) ExitProcess(static_cast<UINT>(hr)); }
void tint(unsigned c){ brush->SetColor(ColorF(c)); }
void box(float x,float y,float w,float h,unsigned c,float r=0) {
    tint(c);
    canvas->FillRoundedRectangle(RoundedRect(RectF(x,y,x+w,y+h),r,r),brush.Get());
}
void disk(float x,float y,float radius,unsigned c){
    tint(c);
    canvas->FillEllipse(Ellipse(Point2F(x,y),radius,radius),brush.Get());
}
void label(const std::wstring &s,float x,float y,float size,unsigned c,bool bold=false) {
    ComPtr<IDWriteTextFormat> font;
    ok(fonts->CreateTextFormat(L"Segoe UI",nullptr,bold ? DWRITE_FONT_WEIGHT_SEMI_BOLD :
        DWRITE_FONT_WEIGHT_NORMAL,DWRITE_FONT_STYLE_NORMAL,DWRITE_FONT_STRETCH_NORMAL,
        size,L"en-US",&font));
    tint(c);
    canvas->DrawText(s.data(),static_cast<UINT32>(s.size()),font.Get(),RectF(x,y,W,y+2*size),brush.Get());
}
void render(){
    auto c=colors[palette];
    canvas->BeginDraw();
    canvas->Clear(ColorF(paper));
    disk(44,37,13,ink);
    disk(48,33,7,paper);
    label(L"Solstice",68,18,26,ink,true);
    label(L"Artboard   /   01",777,27,16,0x526567);
    box(0,75,960,1,0xE4E3DE);
    box(32,104,566,405,c[0]);
    disk(315,362-180*altitude,84,0xFFF5D8);
    for(int i=0;i<3;i++) {
        for(int j=0;j<566;j++) {
            const float x=static_cast<float>(j);
            float h=182-i*51+34*std::sin(x/105.f+i*2.4f)+12*std::sin(x/50.f+i);
            box(32+x,509-h,1.1f,h,c[i+1]);
        }
    }
    label(L"Color palette",646,108,23,ink,true);
    for(int i=0;i<3;i++){
        float y=155.f+55*i;
        box(646,y,275,46,palette==i?ink:0xEFEFEB,8);
        for(int j=0;j<3;j++) disk(669.f+12*j,y+23,10,colors[i][j]);
        label(names[i],724,y+10,17,palette==i?paper:ink,true);
        if(palette==i) disk(894,y+23,4,paper);
    }
    label(L"Sun height",646,347,19,ink,true);
    label(std::to_wstring(int(altitude*100+.5f))+L"%",878,347,17,ink);
    box(655,402,254,5,0xD5D9D7,2);
    box(655,402,254*altitude,5,ink,2);
    disk(655+254*altitude,404,10,ink);
    disk(655+254*altitude,404,4,paper);
    label(L"Landscape     /     01",646,469,15,0x61706D);
    ok(canvas->EndDraw());
}
LRESULT CALLBACK proc(HWND h,UINT msg,WPARAM wp,LPARAM lp) {
    int x=GET_X_LPARAM(lp), y=GET_Y_LPARAM(lp);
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
        dragging=x>=640 && x<930 && y>=382 && y<427;
        if(x>=646 && x<921 && y>=155 && y<320 && (y-155)%55<46)
            palette=(y-155)/55;
        render(); return 0;
    case WM_MOUSEMOVE:
        if(dragging && (wp & MK_LBUTTON)) {
            altitude=std::clamp((x-655)/254.f,0.f,1.f);
            render();
        }
        return 0;
    case WM_LBUTTONUP: dragging=false; return 0;
    case WM_KEYDOWN:
        if(wp==VK_RIGHT && (lp & (1<<24)) && ((lp>>16)&255)==0x4d){
            palette=(palette+1)%3;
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
        PixelFormat(),96,96),HwndRenderTargetProperties(hwnd,SizeU(W,H)),&canvas));
    ok(canvas->CreateSolidColorBrush(ColorF(ink),&brush));
    ok(DWriteCreateFactory(DWRITE_FACTORY_TYPE_SHARED,__uuidof(IDWriteFactory),
        reinterpret_cast<IUnknown**>(fonts.GetAddressOf())));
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
