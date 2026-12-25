from django.conf import settings
from django.utils import timezone


def tenant_context(request):
    """
    Context processor that injects the resolved tenant, active menu items,
    and convenience flags into all template contexts.
    """
    tenant = getattr(request, "tenant", None)
    menu_items = tenant.get_menu_items() if tenant else []

    admin_available_sessions = []
    active_admin_session = ""
    if tenant and getattr(request, "user", None) and request.user.is_authenticated:
        try:
            from apps.courses.models import AcademyBatch

            batch_sessions = list(
                AcademyBatch.objects.filter(tenant=tenant)
                .exclude(session="")
                .values_list("session", flat=True)
                .distinct()
            )
        except Exception:
            batch_sessions = []

        cur_year = timezone.now().year
        default_years = [str(cur_year), str(cur_year - 1), f"{cur_year}-{str(cur_year + 1)[-2:]}"]
        seen = set()
        merged = []
        for s in batch_sessions + default_years:
            s_clean = (s or "").strip()
            if s_clean and s_clean not in seen:
                seen.add(s_clean)
                merged.append(s_clean)
        admin_available_sessions = sorted(merged, reverse=True)
        active_admin_session = request.session.get(f"admin_active_session_{tenant.id}", "")

    livechat_has_identity = False
    if tenant:
        if getattr(request, "user", None) and request.user.is_authenticated:
            livechat_has_identity = True
        elif hasattr(request, "session") and request.session.get(f"livechat_guest_user_id_{tenant.id}"):
            livechat_has_identity = True
    
    platform_main_domain = getattr(settings, "PLATFORM_MAIN_DOMAIN", "course.webkoders.com").strip().lower()
    scheme = "https" if request.is_secure() else "http"
    if not request.is_secure() and ("localhost" in request.get_host() or "127.0.0.1" in request.get_host()):
        host_with_port = request.get_host()
        platform_url = f"{scheme}://{host_with_port}/"
    else:
        platform_url = f"https://{platform_main_domain}/"

    return {
        "current_tenant": tenant,
        "is_tenant_site": tenant is not None,
        "tenant_menu_items": menu_items,
        "admin_available_sessions": admin_available_sessions,
        "active_admin_session": active_admin_session,
        "livechat_has_identity": livechat_has_identity,
        "PLATFORM_MAIN_DOMAIN": platform_main_domain,
        "platform_url": platform_url,
    }
