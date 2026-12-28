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
constexpr int W = 1440, H = 810;
constexpr unsigned surface = 0x1A1A1E, sidebar = 0x121215, ink = 0xF7F6FA;
constexpr unsigned muted = 0xB0AFB9, secondary = 0x94949E, accent = 0xC4B8FF;
constexpr float center = 854, left = 454, right = 1254;
ComPtr<ID2D1Factory> factory;
ComPtr<ID2D1HwndRenderTarget> canvas;
ComPtr<IDWriteFactory> fonts;
ComPtr<ID2D1SolidColorBrush> brush;

void ok(HRESULT hr) {
    if (FAILED(hr)) ExitProcess(static_cast<UINT>(hr));
}
void box(float x, float y, float w, float h, unsigned color, float radius=0) {
    brush->SetColor(ColorF(color));
    canvas->FillRoundedRectangle(RoundedRect(RectF(x,y,x+w,y+h),radius,radius),brush.Get());
}
void line(float x, float y, float endX, float endY, unsigned color, float weight=1.8f) {
    brush->SetColor(ColorF(color));
    canvas->DrawLine(Point2F(x,y),Point2F(endX,endY),brush.Get(),weight);
}
void dot(float x, float y, float r, unsigned color) {
    brush->SetColor(ColorF(color));
    canvas->FillEllipse(Ellipse(Point2F(x,y),r,r),brush.Get());
}
void outline(float x, float y, float w, float h, float r, unsigned color, float weight=1.6f) {
    brush->SetColor(ColorF(color));
    canvas->DrawRoundedRectangle(RoundedRect(RectF(x,y,x+w,y+h),r,r),brush.Get(),weight);
}
float text(const std::wstring &value, float x, float y, float size, unsigned color,
           bool bold=false, bool centered=false, const wchar_t *family=L"Segoe UI") {
    ComPtr<IDWriteTextFormat> font;
    ok(fonts->CreateTextFormat(family,nullptr,bold ? DWRITE_FONT_WEIGHT_SEMI_BOLD :
        DWRITE_FONT_WEIGHT_NORMAL,DWRITE_FONT_STYLE_NORMAL,DWRITE_FONT_STRETCH_NORMAL,
        size,L"en-US",&font));
    ComPtr<IDWriteTextLayout> layout;
    ok(fonts->CreateTextLayout(value.c_str(),UINT32(value.size()),font.Get(),1600,90,&layout));
    DWRITE_TEXT_METRICS m{};
    ok(layout->GetMetrics(&m));
    if (centered) x -= .5f*m.width;
    brush->SetColor(ColorF(color));
    canvas->DrawTextLayout(Point2F(x,y-m.height*.5f),layout.Get(),brush.Get());
    return x+m.widthIncludingTrailingWhitespace;
}

// A loop of fine elliptical petals is the only illustration in the chat.
void symbol(float x, float y, float radius) {
    D2D1_MATRIX_3X2_F original;
    canvas->GetTransform(&original);
    for (int i=0; i<12; ++i) {
        float t = i/11.f;
        brush->SetColor(ColorF(.53f+.37f*t, .48f+.39f*t, 1.f));
        canvas->SetTransform(Matrix3x2F::Rotation(30.f*i,Point2F(x,y))*original);
        canvas->DrawEllipse(Ellipse(Point2F(x,y-radius*.36f),radius*.29f,radius*.59f),
                            brush.Get(),std::max(1.5f,radius*.05f));
    }
    canvas->SetTransform(original);
}

enum Action { None, Compose, Send, Shorten, Restore, NewChat, Sidebar, File };
Action hover = None, pressed = None;
bool focused = false, compact = false, expanded = true, notesOpen = false;
std::wstring draft, question;
ULONGLONG sentAt = 0, answerAt = 0;
const wchar_t *initialReply[] = {
    L"We\u2019re ready for Friday\u2019s launch.",
    L"Design and engineering have signed off. The new workspace",
    L"goes live at 10 am PT, and Maya will run the customer demo.",
    L"Please send any last-minute changes by Thursday at noon."
};
const wchar_t *shortReply[] = {
    L"Friday\u2019s launch is set for 10 am PT.",
    L"Maya will lead the demo. Send any final changes by noon on Thursday."
};

float elapsed(ULONGLONG since) {
    return float(GetTickCount64()-since)/1000.f;
}
float easeOut(float value) {
    float rest = 1-std::clamp(value,0.f,1.f);
    return 1-rest*rest*rest;
}
float composerY() {
    return sentAt ? 368 + 276*easeOut(elapsed(sentAt)/.38f) : 368;
}
float offset() { return expanded ? 0.f : -134.f; }
bool complete() { return answerAt && elapsed(answerAt) > (compact ? 1.45f : 2.65f); }
float actionY() { return compact ? 387.f : 477.f; }

void drawSidebar() {
    box(0,0,268,H,sidebar);
    box(267,0,1,H,0x303035);
    symbol(39,40,18);
    text(L"Aster",68,39,25,ink,true);
    box(16,91,235,44,hover==NewChat ? 0x36363D : 0x27272D,11);
    outline(32,105,16,16,4,ink);
    box(39,103,11,8,hover==NewChat ? 0x36363D : 0x27272D);
    line(39,114,49,104,ink,2.5f);
    text(L"New chat",65,112,17,ink,true);
    outline(32,155,14,14,7,muted);
    line(44,167,50,173,muted);
    text(L"Search",65,163,17,muted);
    for (int i=0;i<3;i++) line(33.f+5*i,201,33.f+5*i,218,muted,2);
    line(47,202,51,217,muted,2);
    text(L"Library",65,209,17,muted);
    text(L"Pinned",31,281,15,secondary,true);
    const wchar_t *pinned[] = {L"Studio voice guide", L"Product roadmap"};
    for (int i=0;i<2;i++) {
        float y = 325.f+42*i;
        outline(33,y-6,17,13,2,muted);
        line(34,y-9,40,y-9,muted);
        text(pinned[i],65,y,16,ink);
    }
    text(L"Recent",31,435,15,secondary,true);
    const wchar_t *history[] = {L"Launch update",L"Onboarding copy",L"Weekly design review",L"Research highlights"};
    int first = sentAt ? 0 : 1;
    if (sentAt) box(16,459,235,40,0x29282F,9);
    for(int i=first;i<4;i++)
        text(history[i],32,479.f+(i-first)*42,16,i==0 ? ink : muted);
    box(22,722,224,1,0x303035);
    dot(45,765,19,0x47415F);
    text(L"AM",45,765,13,0xEFEAFF,true,true);
    text(L"Alex Morgan",77,754,16,ink,true);
    text(L"Studio team",77,776,14,secondary);
}

void fileChip(float x,float y) {
    box(x,y,211,45,hover==File || notesOpen ? 0x3E3C4A : 0x333339,11);
    outline(x+.5f,y+.5f,210,44,11,0x4B4A54,1);
    outline(x+16,y+12,16,21,3,accent);
    line(x+20,y+19,x+28,y+19,accent,1.4f);
    line(x+20,y+24,x+26,y+24,accent,1.4f);
    text(L"Launch notes.md",45+x,22+y,16,ink,true);
}

void drawComposer() {
    bool reply = sentAt != 0;
    float top = composerY(), height = reply ? 124.f : 177.f;
    float bar = top+height-34;
    box(left,top+6,800,height,0x151519,24);
    box(left,top,800,height,0x27272C,24);
    outline(left,top,800,height,24,focused ? 0x9990C9 : 0x494950,focused ? 1.8f : 1.2f);
    if (!reply) fileChip(left+21,top+18);
    float y = reply ? top+34 : top+90;
    if (draft.empty())
        text(reply ? L"Ask a follow-up" : L"Ask about your notes",left+25,y,21,secondary);
    float end=text(draft,left+25,y,21,ink);
    if (focused) box(end+1,y-12,2,25,accent,1);
    line(left+24,bar,left+43,bar,muted,2);
    line(left+33.5f,bar-9.5f,left+33.5f,bar+9.5f,muted,2);
    box(left+61,bar-9,1,18,0x53535B);
    text(L"Aster Pro",left+80,bar-1,16,muted,true);
    line(left+161,bar-2,left+166,bar+3,muted);
    line(left+166,bar+3,left+171,bar-2,muted);
    float cx=right-36;
    dot(cx,bar,21,draft.empty()?0x404046:hover==Send?0xE2DBFF:accent);
    unsigned arrow=draft.empty()?secondary:0x272331;
    line(cx,bar-9,cx,bar+10,arrow,2.4f);
    line(cx-8,bar-1,cx,bar-9,arrow,2.4f);
    line(cx,bar-9,cx+8,bar-1,arrow,2.4f);
}

void drawThread() {
    float age=elapsed(answerAt);
    fileChip(right-211,105);
    box(right-482,161,482,55,0x302E3D,19);
    text(question,right-457,188,20,ink);
    symbol(left+15,276,16);
    text(L"Aster",left+43,275,19,ink,true);
    if(age<.42f) {
        for(int i=0;i<3;i++) dot(left+126+i*12,276-3*std::sin(12*age-i),3,accent);
        return;
    }
    // Offline sample copy appears in word groups, timed from the submit event.
    int chars = int((age-.42f)*106);
    for(int i=0;i<(compact?2:4);i++) {
        std::wstring row = compact ? shortReply[i] : initialReply[i];
        if (chars<=0) break;
        if(chars<int(row.size())) {
            auto split = row.find(L' ',chars);
            row = row.substr(0,split);
        }
        float y = 327.f+i*39+(i==3?12.f:0);
        text(row,left,y,i==0?26.f:20.f,ink,i==0);
        chars-=int(row.size())+1;
    }
    if (complete()) {
        float y=actionY();
        unsigned border = hover==Shorten || hover==Restore ? accent : 0x52515C;
        box(left,y,184,42,pressed==Shorten?0x3A3746:0x242429,21);
        outline(left,y,184,42,21,border,1.2f);
        for (int i=0;i<3;i++) line(left+20,y+15+i*6,left+36-i*3,y+15+i*6,accent,1.65f);
        text(compact?L"Restore draft":L"Make it shorter",left+49,y+20,16,ink,true);
    }
}

void render() {
    canvas->BeginDraw();
    canvas->Clear(ColorF(surface));
    if (expanded) drawSidebar();
    float x=expanded?231.f:36.f;
    outline(x-10,31,21,17,4,muted);
    line(x-3,31,x-3,48,muted,1.5f);
    if (!expanded) text(L"Aster",70,39,23,ink,true);
    if (sentAt) text(L"Launch update",center+offset(),39,17,muted,true,true);
    for(int i=0;i<3;i++) dot(1386.f+i*8,39,2,muted);
    canvas->SetTransform(Matrix3x2F::Translation(offset(),0));
    if (!sentAt) {
        symbol(center,219,40);
        text(L"How can I help, Alex?",center,303,45,ink,false,true,L"Georgia");
    } else {
        drawThread();
    }
    drawComposer();
    if(notesOpen) {
        float y=sentAt ? 161.f : 213.f;
        box(left,y,800,140,0x313138,15);
        text(L"Launch notes.md",left+25,y+28,18,ink,true);
        text(L"Friday, 10 am PT     New workspace goes live",left+25,y+65,17,ink);
        text(L"Design and engineering approved. Maya leads the customer demo.",left+25,y+93,17,ink);
        text(L"Final changes due Thursday at noon.",left+25,y+119,17,ink);
    }
    canvas->SetTransform(Matrix3x2F::Identity());
    outline(.75f,.75f,W-1.5f,H-1.5f,22,0x3A3A40,1.5f);
    ok(canvas->EndDraw());
}

Action hit(float x, float y) {
    if (y<62 && std::abs(x-(expanded?231.f:36.f))<21) return Sidebar;
    if (expanded && x<255 && y>=90 && y<=137) return NewChat;
    x-=offset();
    if (x<left || x>right) return None;
    if (sentAt && complete() && x<left+184 && y>=actionY() && y<=actionY()+42)
        return compact ? Restore : Shorten;
    if (sentAt && x>=right-211 && y>=105 && y<150) return File;
    float dy=y-composerY();
    float height=sentAt ? 124.f : 177.f;
    if (dy<0 || dy>height) return None;
    if (!sentAt && x<left+231 && dy>18 && dy<63) return File;
    if (x>right-60 && dy>height-60) return Send;
    return Compose;
}

void activate(Action action) {
    focused = action==Compose;
    notesOpen = action==File && !notesOpen;
    if (action==Sidebar) expanded=!expanded;
    if (action==NewChat) {
        draft.clear();
        question.clear();
        sentAt=answerAt=0;
    }
    if (action==Send && !draft.empty()) {
        question=draft;
        draft.clear();
        sentAt=answerAt=GetTickCount64();
        compact=false;
    }
    if (action==Shorten || action==Restore) {
        compact=action==Shorten;
        answerAt=GetTickCount64();
    }
}

LRESULT CALLBACK proc(HWND h,UINT msg,WPARAM wp,LPARAM lp) {
    switch(msg) {
    case WM_WINDOWPOSCHANGING: {
        auto p=reinterpret_cast<WINDOWPOS*>(lp);
        p->x=p->y=0;
        p->flags |= SWP_NOACTIVATE;
        break;
    }
    case WM_PRINT: case WM_PRINTCLIENT: return 0;
    case WM_MOUSEACTIVATE: return MA_NOACTIVATE;
    case WM_LBUTTONDOWN:
    case WM_LBUTTONUP:
    case WM_MOUSEMOVE: {
        Action target=hit(float(GET_X_LPARAM(lp)),float(GET_Y_LPARAM(lp)));
        if(msg==WM_MOUSEMOVE && target==hover) return 0;
        hover=target;
        if(msg==WM_LBUTTONDOWN) pressed=target;
        if(msg==WM_LBUTTONUP) {
            if(pressed==target) activate(target);
            pressed=None;
        }
        render();
        return 0;
    }
    case WM_CHAR:
        if(focused && wp>=32 && draft.size()<42) draft+=wchar_t(wp);
        render();
        return 0;
    case WM_KEYDOWN:
        if(wp==VK_RETURN && focused) activate(Send);
        if(wp==VK_BACK && !draft.empty()) draft.pop_back();
        render();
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
        L"Aster GPU fixture",WS_POPUP,-20000,-20000,W,H,nullptr,nullptr,instance,nullptr);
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
