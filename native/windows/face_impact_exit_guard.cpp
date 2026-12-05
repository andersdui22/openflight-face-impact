#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <tlhelp32.h>

#include <cerrno>
#include <cwchar>
#include <limits>
#include <string>

namespace {
DWORD parent_process_id() {
    const HANDLE snapshot = CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0);
    if (snapshot == INVALID_HANDLE_VALUE) return 0;
    PROCESSENTRY32W row{};
    row.dwSize = sizeof(row);
    DWORD parent = 0;
    for (BOOL ok = Process32FirstW(snapshot, &row); ok; ok = Process32NextW(snapshot, &row)) {
        if (row.th32ProcessID == GetCurrentProcessId()) {
            parent = row.th32ParentProcessID;
            break;
        }
    }
    CloseHandle(snapshot);
    return parent;
}

bool write_text(const wchar_t* path, const std::string& value, bool append) {
    const HANDLE file = CreateFileW(path, append ? FILE_APPEND_DATA : GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE, nullptr, append ? OPEN_ALWAYS : CREATE_NEW, FILE_ATTRIBUTE_NORMAL, nullptr);
    if (file == INVALID_HANDLE_VALUE) return false;
    DWORD written = 0;
    const auto size = static_cast<DWORD>(value.size());
    const bool ok = WriteFile(file, value.data(), size, &written, nullptr) && written == size;
    CloseHandle(file);
    return ok;
}

bool exact_image(HANDLE target, const wchar_t* expected) {
    std::wstring image(32768, L'\0');
    DWORD size = static_cast<DWORD>(image.size());
    if (!QueryFullProcessImageNameW(target, 0, image.data(), &size)) return false;
    image.resize(size);
    return CompareStringOrdinal(image.c_str(), -1, expected, -1, TRUE) == CSTR_EQUAL;
}

int guard(HANDLE target, DWORD pid, const wchar_t* expected, const wchar_t* log, const std::wstring& directory) {
    if (!exact_image(target, expected)) return 4;
    if (!write_text((directory + L"\\ready").c_str(), "ready", false)) return 5;
    const auto arm = directory + L"\\arm";
    const auto start = GetTickCount64();
    while (GetFileAttributesW(arm.c_str()) == INVALID_FILE_ATTRIBUTES) {
        const auto status = WaitForSingleObject(target, 25);
        if (status == WAIT_OBJECT_0) return 0;
        if (status != WAIT_TIMEOUT || GetTickCount64() - start >= 5000) return 6;
    }
    const auto status = WaitForSingleObject(target, 5000);
    if (status == WAIT_OBJECT_0) return 0;
    if (status != WAIT_TIMEOUT) return 7;
    // The verified handle, not a second PID lookup, is used for the last resort.
    write_text(log, "{\"event\":\"desktop-exit-watchdog-enforced\",\"gui_pid\":" +
        std::to_string(pid) + "}\n", true);
    return TerminateProcess(target, 0) ? 0 : 8;
}
}

int wmain(int argc, wchar_t** argv) {
    if (argc != 5 || argv[1][0] < L'1' || argv[1][0] > L'9') return 2;
    wchar_t* end = nullptr;
    errno = 0;
    const auto parsed = std::wcstoul(argv[1], &end, 10);
    if (errno || *end != L'\0' || parsed > std::numeric_limits<DWORD>::max()) return 2;
    const auto pid = static_cast<DWORD>(parsed);
    if (pid != parent_process_id()) return 2;
    const HANDLE target = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION | PROCESS_TERMINATE | SYNCHRONIZE, FALSE, pid);
    if (!target) return 3;
    const auto result = guard(target, pid, argv[2], argv[3], argv[4]);
    CloseHandle(target);
    const std::wstring directory = argv[4];
    DeleteFileW((directory + L"\\arm").c_str());
    DeleteFileW((directory + L"\\ready").c_str());
    RemoveDirectoryW(directory.c_str());
    return result;
}
