#pragma once
#include <string>
#include <Windows.h>
#include <winhttp.h>
#include <fstream>
#include <sstream>
#include <nlohmann/json.hpp>

#pragma comment(lib, "winhttp.lib")

namespace LicenseManager
{
    // Configuration
    const std::string API_URL = "127.0.0.1"; // Localhost - bot runs on your PC
    const int API_PORT = 8080;
    const std::string API_SECRET = "75c7b4f35c835df0e2614be0f6ba439eb1029c770cdf1f6d15d27b09654d0191"; // Get this from bot window
    const std::string LICENSE_FILE = "license.dat";

    // Get hardware ID
    inline std::string GetHWID()
    {
        std::string hwid;
        
        // Get CPU info
        int cpuInfo[4] = { 0 };
        __cpuid(cpuInfo, 0);
        char cpu[13];
        memcpy(cpu, &cpuInfo[1], 4);
        memcpy(cpu + 4, &cpuInfo[3], 4);
        memcpy(cpu + 8, &cpuInfo[2], 4);
        cpu[12] = '\0';
        
        // Get volume serial number
        DWORD volumeSerial = 0;
        GetVolumeInformationA("C:\\", NULL, 0, &volumeSerial, NULL, NULL, NULL, 0);
        
        // Combine
        std::stringstream ss;
        ss << cpu << "-" << std::hex << volumeSerial;
        hwid = ss.str();
        
        return hwid;
    }

    // Save license to file
    inline void SaveLicense(const std::string& username, const std::string& license)
    {
        std::ofstream file(LICENSE_FILE, std::ios::binary);
        if (file.is_open())
        {
            nlohmann::json j;
            j["username"] = username;
            j["license"] = license;
            std::string data = j.dump();
            file.write(data.c_str(), data.size());
            file.close();
        }
    }

    // Load saved license
    inline bool LoadSavedLicense(std::string& username, std::string& license)
    {
        std::ifstream file(LICENSE_FILE, std::ios::binary);
        if (!file.is_open())
            return false;

        std::stringstream buffer;
        buffer << file.rdbuf();
        file.close();

        try
        {
            nlohmann::json j = nlohmann::json::parse(buffer.str());
            username = j["username"].get<std::string>();
            license = j["license"].get<std::string>();
            return true;
        }
        catch (...)
        {
            return false;
        }
    }

    // Delete saved license
    inline void DeleteSavedLicense()
    {
        DeleteFileA(LICENSE_FILE.c_str());
    }

    // Verify license with API
    inline bool VerifyLicense(const std::string& username, const std::string& password, 
                             const std::string& license, std::string& errorMsg)
    {
        std::string hwid = GetHWID();
        
        // Create JSON payload
        nlohmann::json payload;
        payload["api_secret"] = API_SECRET;
        payload["username"] = username;
        payload["password"] = password;
        payload["license"] = license;
        payload["hwid"] = hwid;
        std::string jsonData = payload.dump();

        // Initialize WinHTTP
        HINTERNET hSession = WinHttpOpen(L"NovaClient/1.0",
            WINHTTP_ACCESS_TYPE_DEFAULT_PROXY,
            WINHTTP_NO_PROXY_NAME,
            WINHTTP_NO_PROXY_BYPASS, 0);

        if (!hSession)
        {
            errorMsg = "Failed to initialize HTTP";
            return false;
        }

        // Convert API_URL to wide string
        std::wstring wideUrl(API_URL.begin(), API_URL.end());

        HINTERNET hConnect = WinHttpConnect(hSession, wideUrl.c_str(), API_PORT, 0);
        if (!hConnect)
        {
            errorMsg = "Failed to connect to server";
            WinHttpCloseHandle(hSession);
            return false;
        }

        HINTERNET hRequest = WinHttpOpenRequest(hConnect, L"POST", L"/verify",
            NULL, WINHTTP_NO_REFERER,
            WINHTTP_DEFAULT_ACCEPT_TYPES,
            0);

        if (!hRequest)
        {
            errorMsg = "Failed to create request";
            WinHttpCloseHandle(hConnect);
            WinHttpCloseHandle(hSession);
            return false;
        }

        // Set headers
        std::wstring headers = L"Content-Type: application/json\r\n";
        WinHttpAddRequestHeaders(hRequest, headers.c_str(), -1, WINHTTP_ADDREQ_FLAG_ADD);

        // Send request
        BOOL bResults = WinHttpSendRequest(hRequest,
            WINHTTP_NO_ADDITIONAL_HEADERS, 0,
            (LPVOID)jsonData.c_str(), jsonData.length(),
            jsonData.length(), 0);

        if (!bResults)
        {
            errorMsg = "Failed to send request";
            WinHttpCloseHandle(hRequest);
            WinHttpCloseHandle(hConnect);
            WinHttpCloseHandle(hSession);
            return false;
        }

        // Receive response
        bResults = WinHttpReceiveResponse(hRequest, NULL);
        if (!bResults)
        {
            errorMsg = "Failed to receive response";
            WinHttpCloseHandle(hRequest);
            WinHttpCloseHandle(hConnect);
            WinHttpCloseHandle(hSession);
            return false;
        }

        // Read response data
        std::string response;
        DWORD dwSize = 0;
        DWORD dwDownloaded = 0;
        LPSTR pszOutBuffer;

        do
        {
            dwSize = 0;
            if (!WinHttpQueryDataAvailable(hRequest, &dwSize))
                break;

            pszOutBuffer = new char[dwSize + 1];
            if (!pszOutBuffer)
                break;

            ZeroMemory(pszOutBuffer, dwSize + 1);

            if (!WinHttpReadData(hRequest, (LPVOID)pszOutBuffer, dwSize, &dwDownloaded))
            {
                delete[] pszOutBuffer;
                break;
            }

            response.append(pszOutBuffer, dwDownloaded);
            delete[] pszOutBuffer;

        } while (dwSize > 0);

        // Cleanup
        WinHttpCloseHandle(hRequest);
        WinHttpCloseHandle(hConnect);
        WinHttpCloseHandle(hSession);

        // Parse response
        try
        {
            nlohmann::json j = nlohmann::json::parse(response);
            bool success = j["success"].get<bool>();
            std::string message = j["message"].get<std::string>();

            if (success)
            {
                // Save license for future use
                SaveLicense(username, license);
                return true;
            }
            else
            {
                errorMsg = message;
                return false;
            }
        }
        catch (...)
        {
            errorMsg = "Invalid server response";
            return false;
        }
    }
}
