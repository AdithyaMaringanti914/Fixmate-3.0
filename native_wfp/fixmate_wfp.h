#pragma once

#include <stdint.h>

#ifdef _WIN32
  #ifdef FIXMATE_WFP_EXPORTS
    #define FIXMATE_WFP_API __declspec(dllexport)
  #else
    #define FIXMATE_WFP_API __declspec(dllimport)
  #endif
#else
  #define FIXMATE_WFP_API
#endif

#ifdef __cplusplus
extern "C" {
#endif

/* Direction constants */
#define FIXMATE_DIR_OUTBOUND 1
#define FIXMATE_DIR_INBOUND  2

/* Protocol constants */
#define FIXMATE_PROTO_ANY 0
#define FIXMATE_PROTO_TCP 6
#define FIXMATE_PROTO_UDP 17

/* Action constants */
#define FIXMATE_ACTION_ALLOW 1
#define FIXMATE_ACTION_BLOCK 2

/* Address family constants */
#define FIXMATE_AF_IPV4 4
#define FIXMATE_AF_IPV6 6

typedef struct FixmateWfpRuleSpec {
    const wchar_t* rule_name;
    const wchar_t* app_path;       /* Full executable path (optional if empty) */
    int32_t direction;             /* FIXMATE_DIR_OUTBOUND or FIXMATE_DIR_INBOUND */
    int32_t protocol;              /* FIXMATE_PROTO_ANY, TCP (6), UDP (17) */
    int32_t address_family;        /* FIXMATE_AF_IPV4 or FIXMATE_AF_IPV6 */
    const char* remote_ip;         /* Optional IPv4/IPv6 literal */
    uint16_t remote_port;          /* 0 = any */
    uint16_t local_port;           /* 0 = any */
    int32_t action;                /* FIXMATE_ACTION_ALLOW or FIXMATE_ACTION_BLOCK */
    uint8_t weight;                /* 1..15 within FIXMATE sublayer */
    int32_t persistent;            /* 0 = dynamic session (safe default), 1 = persistent */
} FixmateWfpRuleSpec;

typedef struct FixmateWfpInspectSummary {
    uint32_t engine_accessible;
    uint32_t fixmate_provider_present;
    uint32_t fixmate_sublayer_present;
    uint32_t total_providers;
    uint32_t total_sublayers;
    uint32_t fixmate_filter_count;
    uint32_t last_win32_error;
} FixmateWfpInspectSummary;

FIXMATE_WFP_API const char* fixmate_wfp_version(void);
FIXMATE_WFP_API int32_t fixmate_wfp_open_session(int32_t dynamic_session, void** out_handle);
FIXMATE_WFP_API void fixmate_wfp_close_session(void* handle);
FIXMATE_WFP_API int32_t fixmate_wfp_ensure_provider_sublayer(void* handle, int32_t persistent);
FIXMATE_WFP_API int32_t fixmate_wfp_inspect_engine(void* handle, FixmateWfpInspectSummary* out_summary);
FIXMATE_WFP_API int32_t fixmate_wfp_add_rule(void* handle, const FixmateWfpRuleSpec* spec, uint64_t* out_filter_id);
FIXMATE_WFP_API int32_t fixmate_wfp_delete_filter(void* handle, uint64_t filter_id);
FIXMATE_WFP_API int32_t fixmate_wfp_cleanup_all_fixmate_filters(void* handle, uint32_t* out_removed_count);
FIXMATE_WFP_API uint32_t fixmate_wfp_get_last_error(void);

#ifdef __cplusplus
}
#endif
