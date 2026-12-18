#ifndef FIXMATE_WFP_EXPORTS
#define FIXMATE_WFP_EXPORTS
#endif
#ifndef _WIN32_WINNT
#define _WIN32_WINNT 0x0A00
#endif
#ifndef NTDDI_VERSION
#define NTDDI_VERSION 0x0A000000
#endif
#define WIN32_LEAN_AND_MEAN

#include "fixmate_wfp.h"

#include <winsock2.h>
#include <ws2tcpip.h>
#include <windows.h>
#include <initguid.h>
#include <fwpmu.h>
#include <rpc.h>

#include <cstring>
#include <vector>

// Compatibility definitions for toolchains whose fwpmu.h omits standard WFP constants
#ifndef FWPM_SESSION_FLAG_DYNAMIC
#define FWPM_SESSION_FLAG_DYNAMIC 0x00000001
#endif
#ifndef FWPM_PROVIDER_FLAG_PERSISTENT
#define FWPM_PROVIDER_FLAG_PERSISTENT 0x00000001
#endif
#ifndef FWPM_SUBLAYER_FLAG_PERSISTENT
#define FWPM_SUBLAYER_FLAG_PERSISTENT 0x00000001
#endif
#ifndef FWPM_FILTER_FLAG_PERSISTENT
#define FWPM_FILTER_FLAG_PERSISTENT 0x00000001
#endif
#ifndef FWP_E_ALREADY_EXISTS
#define FWP_E_ALREADY_EXISTS 0x80320009L
#endif
#ifdef __MINGW32__
static const GUID FIXMATE_LAYER_ALE_AUTH_CONNECT_V4 = {0xc38d57d1, 0x05a7, 0x4c33, {0x90, 0x4f, 0x7f, 0xbc, 0xee, 0xe6, 0x0e, 0x82}};
static const GUID FIXMATE_LAYER_ALE_AUTH_CONNECT_V6 = {0x4a72393b, 0x319f, 0x44bc, {0x84, 0xc3, 0xba, 0x54, 0xdc, 0xb3, 0xb6, 0xb4}};
static const GUID FIXMATE_LAYER_ALE_AUTH_RECV_ACCEPT_V4 = {0xe1cd9fe7, 0xf4b5, 0x4273, {0x96, 0xc0, 0x59, 0x2e, 0x48, 0x7b, 0x86, 0x50}};
static const GUID FIXMATE_LAYER_ALE_AUTH_RECV_ACCEPT_V6 = {0xa3b42c97, 0x9f04, 0x4672, {0xb8, 0x7e, 0xce, 0xe9, 0xc4, 0x83, 0x25, 0x7f}};
static const GUID FIXMATE_COND_ALE_APP_ID = {0xd78e1e87, 0x8644, 0x4ea5, {0x94, 0x37, 0xd8, 0x09, 0xec, 0xef, 0xc9, 0x71}};
static const GUID FIXMATE_COND_IP_PROTOCOL = {0x3971ef2b, 0x623e, 0x4f9a, {0x8c, 0xb1, 0x6e, 0x79, 0xb8, 0x06, 0xb9, 0xa7}};
static const GUID FIXMATE_COND_IP_REMOTE_ADDRESS = {0xb235ae9a, 0x1d64, 0x49b8, {0xa4, 0x4c, 0x5f, 0xf3, 0xd9, 0x09, 0x50, 0x45}};
static const GUID FIXMATE_COND_IP_REMOTE_PORT = {0xc35a604d, 0xd22b, 0x4e1a, {0x91, 0xb4, 0x68, 0xf6, 0x74, 0xee, 0x67, 0x4b}};
static const GUID FIXMATE_COND_IP_LOCAL_PORT = {0x0c1ba1af, 0x5765, 0x453f, {0xaf, 0x22, 0xa8, 0xf7, 0x91, 0xac, 0x77, 0x5b}};
#define FWPM_LAYER_ALE_AUTH_CONNECT_V4 FIXMATE_LAYER_ALE_AUTH_CONNECT_V4
#define FWPM_LAYER_ALE_AUTH_CONNECT_V6 FIXMATE_LAYER_ALE_AUTH_CONNECT_V6
#define FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V4 FIXMATE_LAYER_ALE_AUTH_RECV_ACCEPT_V4
#define FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V6 FIXMATE_LAYER_ALE_AUTH_RECV_ACCEPT_V6
#define FWPM_CONDITION_ALE_APP_ID FIXMATE_COND_ALE_APP_ID
#define FWPM_CONDITION_IP_PROTOCOL FIXMATE_COND_IP_PROTOCOL
#define FWPM_CONDITION_IP_REMOTE_ADDRESS FIXMATE_COND_IP_REMOTE_ADDRESS
#define FWPM_CONDITION_IP_REMOTE_PORT FIXMATE_COND_IP_REMOTE_PORT
#define FWPM_CONDITION_IP_LOCAL_PORT FIXMATE_COND_IP_LOCAL_PORT
#endif

// Dedicated FIXMATE WFP Provider GUID: {F1A7E001-4B8C-4D2E-9A11-7C3E8B5F0101}
static const GUID FIXMATE_PROVIDER_GUID = {
    0xf1a7e001, 0x4b8c, 0x4d2e, { 0x9a, 0x11, 0x7c, 0x3e, 0x8b, 0x5f, 0x01, 0x01 }
};

// Dedicated FIXMATE WFP Sublayer GUID: {F1A7E002-4B8C-4D2E-9A11-7C3E8B5F0102}
static const GUID FIXMATE_SUBLAYER_GUID = {
    0xf1a7e002, 0x4b8c, 0x4d2e, { 0x9a, 0x11, 0x7c, 0x3e, 0x8b, 0x5f, 0x01, 0x02 }
};

static thread_local uint32_t g_last_wfp_error = 0;

static void set_err(DWORD err) {
    g_last_wfp_error = static_cast<uint32_t>(err);
}

extern "C" {

FIXMATE_WFP_API const char* fixmate_wfp_version(void) {
    return "fixmate_wfp/1.0.0-cleanroom";
}

FIXMATE_WFP_API uint32_t fixmate_wfp_get_last_error(void) {
    return g_last_wfp_error;
}

FIXMATE_WFP_API int32_t fixmate_wfp_open_session(int32_t dynamic_session, void** out_handle) {
    if (!out_handle) {
        set_err(ERROR_INVALID_PARAMETER);
        return 0;
    }
    *out_handle = nullptr;

    FWPM_SESSION0 session;
    ZeroMemory(&session, sizeof(session));
    session.displayData.name = const_cast<wchar_t*>(L"FIXMATE WFP Firewall Session");
    session.displayData.description = const_cast<wchar_t*>(L"FIXMATE managed Windows Filtering Platform session");
    if (dynamic_session) {
        session.flags = FWPM_SESSION_FLAG_DYNAMIC;
    }

    HANDLE engine = nullptr;
    DWORD status = FwpmEngineOpen0(
        nullptr,
        RPC_C_AUTHN_WINNT,
        nullptr,
        &session,
        &engine
    );
    set_err(status);
    if (status != ERROR_SUCCESS || !engine) {
        return 0;
    }

    *out_handle = reinterpret_cast<void*>(engine);
    return 1;
}

FIXMATE_WFP_API void fixmate_wfp_close_session(void* handle) {
    if (handle) {
        FwpmEngineClose0(reinterpret_cast<HANDLE>(handle));
    }
}

FIXMATE_WFP_API int32_t fixmate_wfp_ensure_provider_sublayer(void* handle, int32_t persistent) {
    if (!handle) {
        set_err(ERROR_INVALID_HANDLE);
        return 0;
    }
    HANDLE engine = reinterpret_cast<HANDLE>(handle);

    DWORD status = FwpmTransactionBegin0(engine, 0);
    if (status != ERROR_SUCCESS) {
        set_err(status);
        return 0;
    }

    FWPM_PROVIDER0* existing_provider = nullptr;
    if (FwpmProviderGetByKey0(engine, &FIXMATE_PROVIDER_GUID, &existing_provider) == ERROR_SUCCESS) {
        FwpmFreeMemory0(reinterpret_cast<void**>(&existing_provider));
    } else {
        FWPM_PROVIDER0 provider;
        ZeroMemory(&provider, sizeof(provider));
        provider.providerKey = FIXMATE_PROVIDER_GUID;
        provider.displayData.name = const_cast<wchar_t*>(L"FIXMATE Firewall Provider");
        provider.displayData.description = const_cast<wchar_t*>(L"Authoritative WFP provider for FIXMATE-owned rules");
        provider.flags = persistent ? FWPM_PROVIDER_FLAG_PERSISTENT : 0;
        status = FwpmProviderAdd0(engine, &provider, nullptr);
        if (status != ERROR_SUCCESS && status != FWP_E_ALREADY_EXISTS) {
            FwpmTransactionAbort0(engine);
            set_err(status);
            return 0;
        }
    }

    FWPM_SUBLAYER0* existing_sublayer = nullptr;
    if (FwpmSubLayerGetByKey0(engine, &FIXMATE_SUBLAYER_GUID, &existing_sublayer) == ERROR_SUCCESS) {
        FwpmFreeMemory0(reinterpret_cast<void**>(&existing_sublayer));
    } else {
        FWPM_SUBLAYER0 sublayer;
        ZeroMemory(&sublayer, sizeof(sublayer));
        sublayer.subLayerKey = FIXMATE_SUBLAYER_GUID;
        sublayer.displayData.name = const_cast<wchar_t*>(L"FIXMATE Firewall Sublayer");
        sublayer.displayData.description = const_cast<wchar_t*>(L"Isolated sublayer for FIXMATE application and network rules");
        sublayer.providerKey = const_cast<GUID*>(&FIXMATE_PROVIDER_GUID);
        sublayer.weight = 0x7FFF;
        sublayer.flags = persistent ? FWPM_SUBLAYER_FLAG_PERSISTENT : 0;
        status = FwpmSubLayerAdd0(engine, &sublayer, nullptr);
        if (status != ERROR_SUCCESS && status != FWP_E_ALREADY_EXISTS) {
            FwpmTransactionAbort0(engine);
            set_err(status);
            return 0;
        }
    }

    status = FwpmTransactionCommit0(engine);
    set_err(status);
    return status == ERROR_SUCCESS ? 1 : 0;
}

FIXMATE_WFP_API int32_t fixmate_wfp_inspect_engine(void* handle, FixmateWfpInspectSummary* out_summary) {
    if (!handle || !out_summary) {
        set_err(ERROR_INVALID_PARAMETER);
        return 0;
    }
    ZeroMemory(out_summary, sizeof(FixmateWfpInspectSummary));
    HANDLE engine = reinterpret_cast<HANDLE>(handle);
    out_summary->engine_accessible = 1;

    FWPM_PROVIDER0* prov = nullptr;
    if (FwpmProviderGetByKey0(engine, &FIXMATE_PROVIDER_GUID, &prov) == ERROR_SUCCESS) {
        out_summary->fixmate_provider_present = 1;
        FwpmFreeMemory0(reinterpret_cast<void**>(&prov));
    }

    FWPM_SUBLAYER0* sub = nullptr;
    if (FwpmSubLayerGetByKey0(engine, &FIXMATE_SUBLAYER_GUID, &sub) == ERROR_SUCCESS) {
        out_summary->fixmate_sublayer_present = 1;
        FwpmFreeMemory0(reinterpret_cast<void**>(&sub));
    }

    HANDLE enum_handle = nullptr;
    if (FwpmProviderCreateEnumHandle0(engine, nullptr, &enum_handle) == ERROR_SUCCESS) {
        FWPM_PROVIDER0** entries = nullptr;
        UINT32 count = 0;
        if (FwpmProviderEnum0(engine, enum_handle, 512, &entries, &count) == ERROR_SUCCESS) {
            out_summary->total_providers = count;
            FwpmFreeMemory0(reinterpret_cast<void**>(&entries));
        }
        FwpmProviderDestroyEnumHandle0(engine, enum_handle);
    }

    enum_handle = nullptr;
    if (FwpmSubLayerCreateEnumHandle0(engine, nullptr, &enum_handle) == ERROR_SUCCESS) {
        FWPM_SUBLAYER0** entries = nullptr;
        UINT32 count = 0;
        if (FwpmSubLayerEnum0(engine, enum_handle, 512, &entries, &count) == ERROR_SUCCESS) {
            out_summary->total_sublayers = count;
            FwpmFreeMemory0(reinterpret_cast<void**>(&entries));
        }
        FwpmSubLayerDestroyEnumHandle0(engine, enum_handle);
    }

    // Count ONLY FIXMATE-owned filters (matching FIXMATE_PROVIDER_GUID)
    FWPM_FILTER_ENUM_TEMPLATE0 tmpl;
    ZeroMemory(&tmpl, sizeof(tmpl));
    tmpl.providerKey = const_cast<GUID*>(&FIXMATE_PROVIDER_GUID);
    tmpl.enumType = FWP_FILTER_ENUM_OVERLAPPING;
    tmpl.actionMask = 0xFFFFFFFF;

    enum_handle = nullptr;
    if (FwpmFilterCreateEnumHandle0(engine, &tmpl, &enum_handle) == ERROR_SUCCESS) {
        FWPM_FILTER0** filters = nullptr;
        UINT32 count = 0;
        if (FwpmFilterEnum0(engine, enum_handle, 2048, &filters, &count) == ERROR_SUCCESS) {
            out_summary->fixmate_filter_count = count;
            FwpmFreeMemory0(reinterpret_cast<void**>(&filters));
        }
        FwpmFilterDestroyEnumHandle0(engine, enum_handle);
    }

    out_summary->last_win32_error = 0;
    set_err(ERROR_SUCCESS);
    return 1;
}

FIXMATE_WFP_API int32_t fixmate_wfp_add_rule(void* handle, const FixmateWfpRuleSpec* spec, uint64_t* out_filter_id) {
    if (!handle || !spec || !out_filter_id) {
        set_err(ERROR_INVALID_PARAMETER);
        return 0;
    }
    *out_filter_id = 0;
    HANDLE engine = reinterpret_cast<HANDLE>(handle);

    GUID layer_key;
    if (spec->direction == FIXMATE_DIR_INBOUND) {
        layer_key = (spec->address_family == FIXMATE_AF_IPV6)
            ? FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V6
            : FWPM_LAYER_ALE_AUTH_RECV_ACCEPT_V4;
    } else {
        layer_key = (spec->address_family == FIXMATE_AF_IPV6)
            ? FWPM_LAYER_ALE_AUTH_CONNECT_V6
            : FWPM_LAYER_ALE_AUTH_CONNECT_V4;
    }

    std::vector<FWPM_FILTER_CONDITION0> conditions;
    FWP_BYTE_BLOB* app_id_blob = nullptr;
    FWP_V4_ADDR_AND_MASK v4_mask;
    FWP_V6_ADDR_AND_MASK v6_mask;
    ZeroMemory(&v4_mask, sizeof(v4_mask));
    ZeroMemory(&v6_mask, sizeof(v6_mask));

    if (spec->app_path && spec->app_path[0] != L'\0') {
        DWORD app_status = FwpmGetAppIdFromFileName0(spec->app_path, &app_id_blob);
        if (app_status != ERROR_SUCCESS || !app_id_blob) {
            set_err(app_status);
            return 0;
        }
        FWPM_FILTER_CONDITION0 cond;
        ZeroMemory(&cond, sizeof(cond));
        cond.fieldKey = FWPM_CONDITION_ALE_APP_ID;
        cond.matchType = FWP_MATCH_EQUAL;
        cond.conditionValue.type = FWP_BYTE_BLOB_TYPE;
        cond.conditionValue.byteBlob = app_id_blob;
        conditions.push_back(cond);
    }

    if (spec->protocol == FIXMATE_PROTO_TCP || spec->protocol == FIXMATE_PROTO_UDP) {
        FWPM_FILTER_CONDITION0 cond;
        ZeroMemory(&cond, sizeof(cond));
        cond.fieldKey = FWPM_CONDITION_IP_PROTOCOL;
        cond.matchType = FWP_MATCH_EQUAL;
        cond.conditionValue.type = FWP_UINT8;
        cond.conditionValue.uint8 = static_cast<UINT8>(spec->protocol);
        conditions.push_back(cond);
    }

    if (spec->remote_ip && spec->remote_ip[0] != '\0') {
        if (spec->address_family == FIXMATE_AF_IPV6) {
            IN6_ADDR addr6;
            if (inet_pton(AF_INET6, spec->remote_ip, &addr6) == 1) {
                memcpy(v6_mask.addr, &addr6, 16);
                v6_mask.prefixLength = 128;
                FWPM_FILTER_CONDITION0 cond;
                ZeroMemory(&cond, sizeof(cond));
                cond.fieldKey = FWPM_CONDITION_IP_REMOTE_ADDRESS;
                cond.matchType = FWP_MATCH_EQUAL;
                cond.conditionValue.type = FWP_V6_ADDR_MASK;
                cond.conditionValue.v6AddrMask = &v6_mask;
                conditions.push_back(cond);
            }
        } else {
            IN_ADDR addr4;
            if (inet_pton(AF_INET, spec->remote_ip, &addr4) == 1) {
                v4_mask.addr = ntohl(addr4.s_addr);
                v4_mask.mask = 0xFFFFFFFF;
                FWPM_FILTER_CONDITION0 cond;
                ZeroMemory(&cond, sizeof(cond));
                cond.fieldKey = FWPM_CONDITION_IP_REMOTE_ADDRESS;
                cond.matchType = FWP_MATCH_EQUAL;
                cond.conditionValue.type = FWP_V4_ADDR_MASK;
                cond.conditionValue.v4AddrMask = &v4_mask;
                conditions.push_back(cond);
            }
        }
    }

    if (spec->remote_port > 0) {
        FWPM_FILTER_CONDITION0 cond;
        ZeroMemory(&cond, sizeof(cond));
        cond.fieldKey = FWPM_CONDITION_IP_REMOTE_PORT;
        cond.matchType = FWP_MATCH_EQUAL;
        cond.conditionValue.type = FWP_UINT16;
        cond.conditionValue.uint16 = spec->remote_port;
        conditions.push_back(cond);
    }

    if (spec->local_port > 0) {
        FWPM_FILTER_CONDITION0 cond;
        ZeroMemory(&cond, sizeof(cond));
        cond.fieldKey = FWPM_CONDITION_IP_LOCAL_PORT;
        cond.matchType = FWP_MATCH_EQUAL;
        cond.conditionValue.type = FWP_UINT16;
        cond.conditionValue.uint16 = spec->local_port;
        conditions.push_back(cond);
    }

    FWPM_FILTER0 filter;
    ZeroMemory(&filter, sizeof(filter));
    filter.displayData.name = const_cast<wchar_t*>(spec->rule_name ? spec->rule_name : L"FIXMATE Firewall Rule");
    filter.displayData.description = const_cast<wchar_t*>(L"Managed exclusively by FIXMATE WFP Engine");
    filter.providerKey = const_cast<GUID*>(&FIXMATE_PROVIDER_GUID);
    filter.subLayerKey = FIXMATE_SUBLAYER_GUID;
    filter.layerKey = layer_key;
    filter.weight.type = FWP_UINT8;
    filter.weight.uint8 = (spec->weight > 0 && spec->weight <= 15) ? spec->weight : 8;
    filter.action.type = (spec->action == FIXMATE_ACTION_BLOCK) ? FWP_ACTION_BLOCK : FWP_ACTION_PERMIT;
    filter.flags = spec->persistent ? FWPM_FILTER_FLAG_PERSISTENT : 0;
    filter.numFilterConditions = static_cast<UINT32>(conditions.size());
    filter.filterCondition = conditions.empty() ? nullptr : conditions.data();

    DWORD status = FwpmTransactionBegin0(engine, 0);
    if (status == ERROR_SUCCESS) {
        UINT64 fid = 0;
        status = FwpmFilterAdd0(engine, &filter, nullptr, &fid);
        if (status == ERROR_SUCCESS) {
            status = FwpmTransactionCommit0(engine);
            if (status == ERROR_SUCCESS) {
                *out_filter_id = fid;
            }
        } else {
            FwpmTransactionAbort0(engine);
        }
    }

    if (app_id_blob) {
        FwpmFreeMemory0(reinterpret_cast<void**>(&app_id_blob));
    }
    set_err(status);
    return status == ERROR_SUCCESS ? 1 : 0;
}

FIXMATE_WFP_API int32_t fixmate_wfp_delete_filter(void* handle, uint64_t filter_id) {
    if (!handle || filter_id == 0) {
        set_err(ERROR_INVALID_PARAMETER);
        return 0;
    }
    HANDLE engine = reinterpret_cast<HANDLE>(handle);
    DWORD status = FwpmTransactionBegin0(engine, 0);
    if (status != ERROR_SUCCESS) {
        set_err(status);
        return 0;
    }
    status = FwpmFilterDeleteById0(engine, filter_id);
    if (status == ERROR_SUCCESS) {
        status = FwpmTransactionCommit0(engine);
    } else {
        FwpmTransactionAbort0(engine);
    }
    set_err(status);
    return status == ERROR_SUCCESS ? 1 : 0;
}

FIXMATE_WFP_API int32_t fixmate_wfp_cleanup_all_fixmate_filters(void* handle, uint32_t* out_removed_count) {
    if (!handle) {
        set_err(ERROR_INVALID_HANDLE);
        return 0;
    }
    if (out_removed_count) *out_removed_count = 0;
    HANDLE engine = reinterpret_cast<HANDLE>(handle);

    FWPM_FILTER_ENUM_TEMPLATE0 tmpl;
    ZeroMemory(&tmpl, sizeof(tmpl));
    tmpl.providerKey = const_cast<GUID*>(&FIXMATE_PROVIDER_GUID);
    tmpl.enumType = FWP_FILTER_ENUM_OVERLAPPING;
    tmpl.actionMask = 0xFFFFFFFF;

    HANDLE enum_handle = nullptr;
    DWORD status = FwpmFilterCreateEnumHandle0(engine, &tmpl, &enum_handle);
    if (status != ERROR_SUCCESS) {
        set_err(status);
        return 0;
    }

    FWPM_FILTER0** filters = nullptr;
    UINT32 count = 0;
    status = FwpmFilterEnum0(engine, enum_handle, 4096, &filters, &count);
    FwpmFilterDestroyEnumHandle0(engine, enum_handle);
    if (status != ERROR_SUCCESS) {
        set_err(status);
        return 0;
    }

    uint32_t removed = 0;
    status = FwpmTransactionBegin0(engine, 0);
    if (status == ERROR_SUCCESS) {
        for (UINT32 i = 0; i < count; ++i) {
            if (filters[i] && IsEqualGUID(filters[i]->subLayerKey, FIXMATE_SUBLAYER_GUID)) {
                if (FwpmFilterDeleteById0(engine, filters[i]->filterId) == ERROR_SUCCESS) {
                    ++removed;
                }
            }
        }
        status = FwpmTransactionCommit0(engine);
    }
    if (filters) {
        FwpmFreeMemory0(reinterpret_cast<void**>(&filters));
    }
    if (out_removed_count) *out_removed_count = removed;
    set_err(status);
    return status == ERROR_SUCCESS ? 1 : 0;
}

} // extern "C"
