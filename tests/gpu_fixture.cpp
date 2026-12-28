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
constexpr unsigned surface = 0x1D1D1F, sidebar = 0x151516, ink = 0xF2F2F4;
constexpr unsigned muted = 0xB0B0B5, secondary = 0x98989F, accent = 0x80B8FF;
constexpr float left = 435, right = 1295;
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

enum Action { None, Compose, Send, Shorten, Restore, NewChat, Sidebar, File };
Action hover = None, pressed = None;
bool focused = false, compact = false, expanded = true, notesOpen = false;
bool newChat = false;
std::wstring draft, question;
ULONGLONG sentAt = 0, answerAt = 0;

float elapsed(ULONGLONG since) {
    return float(GetTickCount64()-since)/1000.f;
}
float offset() { return expanded ? 0.f : -145.f; }
float actionY() { return compact ? 426.f : 518.f; }
bool complete() { return answerAt && elapsed(answerAt) > (compact ? 1.6f : 2.9f); }

void drawSidebar() {
    box(0,0,290,H,sidebar);
    box(289,0,1,H,0x343435);
    text(L"Aster",27,34,21,ink,true);
    if (hover==Sidebar) box(235,15,38,38,0x2E2E30,6);
    outline(244,26,20,16,3,muted);
    line(251,26,251,42,muted,1.5f);
    box(16,76,257,40,hover==NewChat ? 0x353537 : 0x262628,7);
    line(32,96,46,96,ink);
    line(39,89,39,103,ink);
    text(L"New chat",61,95,17,ink,true);
    const wchar_t *history[] = {
        L"Friday launch", L"Q3 customer interviews", L"Revise the studio brief",
        L"Changelog for version 2.4", L"Offsite agenda", L"April expenses",
        L"Review onboarding copy", L"Notes from user research", L"Berlin itinerary"
    };
    const wchar_t *sections[] = {L"Today", L"Yesterday", L"Previous 7 days"};
    for (int group=0; group<3; ++group) {
        float top=156.f+group*184.f;
        text(sections[group],29,top,14,secondary,true);
        for (int row=0; row<3; ++row) {
            int i=group*3+row;
            float y=top+37+row*40;
            bool selected=i==0 && !newChat;
            if(selected) box(16,y-18,257,37,0x303032,7);
            text(history[i],29,y,16.5f,selected ? ink : 0xCECED1,selected);
        }
    }
    box(22,739,246,1,0x303032);
    text(L"Alex Morgan",29,773,16,ink,true);
    text(L"Studio",212,773,15,muted);
}

void drawComposer() {
    box(left,660,860,112,0x29292C,16);
    outline(left,660,860,112,16,focused ? 0x729DCF : 0x4A4A4F,1.5f);
    if(draft.empty()) text(L"Message Aster",left+22,691,21,secondary);
    float end=text(draft,left+22,691,21,ink);
    if(focused) box(end+1,679,2,25,accent);
    text(L"Launch notes.md",left+22,742,16,hover==File ? ink : muted);
    float x=right-32, y=740;
    dot(x,y,19,draft.empty() ? 0x414144 : hover==Send ? 0x629FF9 : 0x3083F7);
    unsigned arrow=draft.empty() ? muted : 0xFFFFFF;
    line(x,y-8,x,y+9,arrow,2.2f);
    line(x-7,y-1,x,y-8,arrow,2.2f);
    line(x,y-8,x+7,y-1,arrow,2.2f);
}

void drawContext() {
    box(right-459,148,459,54,0x303033,17);
    text(L"Where do we stand on Friday\u2019s launch?",right-435,174,21,ink);
    text(L"Aster",left,256,18,ink,true);
    text(L"Design and engineering have signed off. Here\u2019s the plan for this week.",left,301,21,ink);
    const wchar_t *labels[] = {L"Thursday, noon", L"Friday, 10 am PT", L"After launch"};
    const wchar_t *details[] = {L"Send Maya any final edits.", L"The new workspace goes live.",
                                L"Maya leads the customer walkthrough."};
    for(int i=0;i<3;i++) {
        float y=365.f+i*50;
        text(labels[i],left,y,20,ink,true);
        text(details[i],left+198,y,20,0xDDDDDF);
    }
}

void drawThread() {
    float age=elapsed(answerAt);
    box(right-466,153,466,54,0x303033,17);
    text(question,right-442,179,21,ink);
    text(L"Aster",left,261,18,ink,true);
    if(age<.42f) {
        for(int i=0;i<3;i++) dot(left+85+i*11,261-3*std::sin(12*age-i),3,muted);
        return;
    }
    // Offline sample copy is revealed in word groups after submission.
    const wchar_t *initial[] = {
        L"Hi team,",
        L"Design and engineering have signed off. The new workspace goes live",
        L"Friday at 10 am PT. Maya will lead the customer walkthrough afterward.",
        L"Please send Maya any final edits by noon on Thursday. Thanks!"
    };
    const wchar_t *shortened[] = {
        L"We go live Friday at 10 am PT. Maya will lead the customer demo.",
        L"Please send her any final edits by noon on Thursday."
    };
    int chars=int((age-.42f)*99);
    for(int i=0; i<(compact ? 2 : 4) && chars>0; ++i) {
        std::wstring row=compact ? shortened[i] : initial[i];
        if(chars<int(row.size())) row=row.substr(0,row.find(L' ',chars));
        float y=307.f+36*i;
        if(!compact && i>=1) y+=17;
        if(!compact && i==3) y+=17;
        text(row,left,y,21,ink);
        chars-=int(row.size())+1;
    }
    if(complete()) {
        float y=actionY();
        bool over=hover==Shorten || hover==Restore;
        box(left,y,166,39,over ? 0x39393D : 0x29292C,8);
        outline(left,y,166,39,8,over ? 0x747479 : 0x47474B,1);
        text(compact ? L"Restore draft" : L"Make it shorter",left+83,y+19,17,ink,true,true);
    }
}

void render() {
    canvas->BeginDraw();
    canvas->Clear(ColorF(surface));
    if(expanded) drawSidebar();
    if(!expanded) {
        outline(27,26,20,16,3,muted);
        line(34,26,34,42,muted,1.5f);
    }
    float header=expanded ? 290.f : 0.f;
    box(header,66,W-header,1,0x363638);
    text(newChat ? L"New chat" : L"Friday launch",header+(expanded?32:72),33,19,ink,true);
    text(notesOpen ? L"Close notes" : L"View notes",W-122,33,16,hover==File ? ink : accent,true);
    canvas->SetTransform(Matrix3x2F::Translation(offset(),0));
    if(sentAt) {
        drawThread();
    } else if(!newChat) {
        drawContext();
    }
    drawComposer();
    if(notesOpen) {
        box(left,114,860,236,0x262629,12);
        outline(left,114,860,236,12,0x454549,1);
        text(L"Launch notes.md",left+30,157,21,ink,true);
        text(L"Friday, 10 am PT     New workspace goes live",left+30,217,19,ink);
        text(L"Design and engineering approved. Maya leads the customer demo.",left+30,255,19,ink);
        text(L"Final changes due Thursday at noon.",left+30,293,19,ink);
    }
    canvas->SetTransform(Matrix3x2F::Identity());
    outline(.75f,.75f,W-1.5f,H-1.5f,16,0x424246,1.5f);
    ok(canvas->EndDraw());
}

Action hit(float x,float y) {
    if (y<62 && std::abs(x-(expanded ? 254.f : 37.f))<21) return Sidebar;
    if (y<62 && x>W-138) return File;
    if (expanded && x<275 && y>=76 && y<=116) return NewChat;
    x-=offset();
    if (x<left || x>right) return None;
    if (sentAt && complete() && x<left+166 && y>=actionY() && y<=actionY()+39)
        return compact ? Restore : Shorten;
    if (y<660 || y>772) return None;
    if (x>right-60 && y>715) return Send;
    if (x<left+164 && y>720) return File;
    return Compose;
}

void activate(Action action) {
    focused = action==Compose;
    notesOpen = action==File && !notesOpen;
    if (action==Sidebar) expanded=!expanded;
    if (action==NewChat) {
        draft.clear();
        question.clear();
        newChat=true;
        sentAt=answerAt=0;
    }
    if (action==Send && !draft.empty()) {
        question=draft;
        newChat=false;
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
