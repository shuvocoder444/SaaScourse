import re
import secrets
import time

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from apps.tenants.models import Tenant, TenantSMSSetting



from apps.users.models import TenantMembership







User = get_user_model()







 



 



def login_view(request):



    """



    Modern Authentication & Student Registration Portal.



    - Login: Validates email or mobile + password.



    - Register: Creates user (STUDENT role), assigns tenant membership, logs in.



    """



    if request.user.is_authenticated:



        return redirect("dashboard")







    next_url = request.GET.get("next") or request.POST.get("next") or "/dashboard/"



    current_tenant = getattr(request, "tenant", None)



    initial_mode = request.GET.get("mode") or "login"







    if request.method == "POST":



        demo_role = request.POST.get("demo_role")



        if demo_role:



            demo_email_map = {



                "superadmin": "admin@platform.com",



                "creator": "sarah@academy.com",



                "student": "alex@student.com",



            }



            demo_email = demo_email_map.get(demo_role)



            if demo_email:



                demo_user = User.objects.filter(email=demo_email).first()



                if demo_user:



                    login(request, demo_user)



                    return redirect(next_url)







        auth_mode = request.POST.get("auth_mode", "login")



        identifier = request.POST.get("identifier", "").strip() or request.POST.get("email", "").strip()



        password = request.POST.get("password", "")







        if not identifier or not password:



            messages.error(request, "অনুগ্রহ করে মোবাইল নম্বর/ইমেইল এবং পাসওয়ার্ড প্রদান করুন।")



            return render(



                request,



                "users/login.html",



                {



                    "next": next_url,



                    "current_tenant": current_tenant,



                    "initial_mode": auth_mode,



                    "identifier": identifier,



                },



            )







        # Convert Bengali numbers to standard digits

        bn_to_en = str.maketrans("০১২৩৪৫৬৭৮৯", "0123456789")

        identifier = identifier.translate(bn_to_en).strip()



        # Normalize email / phone

        clean_phone = ""

        if "@" in identifier:

            email = identifier.lower()

        else:

            clean_phone = re.sub(r"[^0-9]", "", identifier)

            if clean_phone.startswith("880") and len(clean_phone) > 11:

                clean_phone = "0" + clean_phone[3:]

            email = f"{clean_phone}@student.academy"



        if auth_mode == "login":

            user = authenticate(request, email=email, password=password)

            if not user and clean_phone:

                phone_user = User.objects.filter(phone_number=clean_phone).first()

                if not phone_user and clean_phone.startswith("0"):

                    phone_user = User.objects.filter(phone_number="88" + clean_phone).first()

                if phone_user and phone_user.check_password(password):

                    user = phone_user



            if user:



                login(request, user)



                if current_tenant:



                    TenantMembership.objects.get_or_create(



                        tenant=current_tenant,



                        user=user,



                        defaults={"role": TenantMembership.Role.STUDENT, "is_active": True},



                    )



                messages.success(request, f"স্বাগতম, {user.get_full_name() or user.email}!")



                return redirect(next_url)



            else:



                messages.error(request, "মোবাইল/ইমেইল অথবা পাসওয়ার্ড সঠিক নয়। অনুগ্রহ করে পুনরায় চেষ্টা করুন।")



                return render(



                    request,



                    "users/login.html",



                    {



                        "next": next_url,



                        "current_tenant": current_tenant,



                        "initial_mode": "login",



                        "identifier": identifier,



                    },



                )







        elif auth_mode == "register":



            full_name = request.POST.get("full_name", "").strip()

            confirm_password = request.POST.get("confirm_password", "")

            if password != confirm_password:

                messages.error(request, "পাসওয়ার্ড এবং কনফার্ম পাসওয়ার্ড মেলেনি! অনুগ্রহ করে পুনরায় চেষ্টা করুন।")

                return render(

                    request,

                    "users/login.html",

                    {

                        "next": next_url,

                        "current_tenant": current_tenant,

                        "initial_mode": "register",

                        "identifier": identifier,

                    },

                )



            if User.objects.filter(email=email).exists():



                messages.info(request, "এই মোবাইল/ইমেইলে ইতিমধ্যে অ্যাকাউন্ট রয়েছে। দয়া করে পাসওয়ার্ড দিয়ে লগইন করুন।")



                return render(



                    request,



                    "users/login.html",



                    {



                        "next": next_url,



                        "current_tenant": current_tenant,



                        "initial_mode": "login",



                        "identifier": identifier,



                    },



                )







            name_parts = full_name.split(" ", 1)



            first_name = name_parts[0] if name_parts else "Student"



            last_name = name_parts[1] if len(name_parts) > 1 else ""







            phone_number = identifier if not ("@" in identifier) else request.POST.get("phone_number", "").strip()



            gender = request.POST.get("gender", "").strip()



            institution_name = request.POST.get("institution_name", "").strip()



            ssc_year = request.POST.get("ssc_year", "").strip()



            hsc_year = request.POST.get("hsc_year", "").strip()



            guardian_phone = request.POST.get("guardian_phone", "").strip()







            user = User.objects.create_user(



                email=email,



                password=password,



                first_name=first_name,



                last_name=last_name,



                phone_number=phone_number,



                gender=gender,



                institution_name=institution_name,



                ssc_year=ssc_year,



                hsc_year=hsc_year,



                guardian_phone=guardian_phone,



            )







            if current_tenant:



                TenantMembership.objects.create(



                    tenant=current_tenant,



                    user=user,



                    role=TenantMembership.Role.STUDENT,



                    is_active=True,



                )







            login(request, user)



            messages.success(request, f"🎉 অ্যাকাউন্ট সফলভাবে তৈরি হয়েছে! স্বাগতম, {user.get_full_name()}।")



            return redirect(next_url)







    return render(



        request,



        "users/login.html",



        {



            "next": next_url,



            "current_tenant": current_tenant,



            "initial_mode": initial_mode,



        },



    )











def logout_view(request):



    """Logs out the user and redirects to home."""



    logout(request)



    messages.info(request, "You have been logged out.")



    return redirect("home")











def universal_dashboard_view(request, tab=None, tab_slug=None):
    tab_map = {
        "varsity-kha": "question_bank",
        "question-bank": "question_bank",
        "exams": "exams",
        "admission": "admission",
        "history": "history",
        "leaderboard": "leaderboard",
        "progress": "progress",
        "premium": "premium",
        "ai": "ai_tutor",
        "ai_tutor": "ai_tutor",
        "profile": "profile",
    }
    resolved_tab = tab or tab_map.get(tab_slug) or tab_slug or request.GET.get("tab") or "overview"



    """



    Universal Smart Dashboard Dispatcher.



    Directs users to the appropriate role-specific dashboard:



    1. Root Domain + Superuser/Staff -> Platform Owner SaaS Executive Dashboard.



    2. Root Domain + Creator -> Platform Hub listing all their academies.



    3. Academy Subdomain + Admin/Instructor -> Instructor Studio Dashboard.



    4. Academy Subdomain + Student -> Student Learning Dashboard.



    """



    if not request.user.is_authenticated:



        return redirect(f"/login/?next={request.path}")







    tenant = getattr(request, "tenant", None)







    # -------------------------------------------------------------



    # CASE A: User is on Root Platform Domain (localhost:8001 / platform.com)



    # -------------------------------------------------------------



    if tenant is None:



        if request.user.is_superuser or request.user.is_staff:



            from apps.tenants.views import platform_admin_dashboard_view



            return platform_admin_dashboard_view(request)







        # Creator / Instructor who owns academies visiting platform root



        owned_academies = Tenant.objects.filter(owner=request.user)



        memberships = TenantMembership.objects.unscoped().filter(user=request.user).select_related("tenant")







        return render(



            request,



            "users/creator_portal.html",



            {



                "owned_academies": owned_academies,



                "memberships": memberships,



            },



        )







    # -------------------------------------------------------------



    # CASE B: User is on an Academy Subdomain (alpha.localhost:8001 / CNAME)



    # -------------------------------------------------------------



    # Check if user is academy owner, superuser, or instructor/admin member



    is_admin_or_instructor = (



        tenant.owner == request.user



        or request.user.is_superuser



    )







    if not is_admin_or_instructor:



        membership = TenantMembership.objects.unscoped().filter(



            tenant=tenant, user=request.user



        ).first()



        if membership and membership.role in [TenantMembership.Role.ADMIN, TenantMembership.Role.INSTRUCTOR]:



            is_admin_or_instructor = True







    if is_admin_or_instructor:



        from apps.courses.views import instructor_course_dashboard



        return instructor_course_dashboard(request)



    else:



        from apps.courses.views import student_learning_dashboard



        return student_learning_dashboard(request, tab=resolved_tab)


def password_reset_request_view(request):
    """Allow students & instructors to reset password via SMS OTP (mobile) or Email link."""
    tenant = getattr(request, "tenant", None)
    if request.method == "POST":
        identifier = request.POST.get("identifier", "").strip()
        if not identifier:
            messages.error(request, "আপনার মোবাইল নম্বর অথবা ইমেইল লিখুন।")
            return redirect("users:password_reset")

        User = get_user_model()
        clean_phone = re.sub(r"[^0-9]", "", identifier)
        user_obj = User.objects.filter(email__iexact=identifier).first()
        if not user_obj and clean_phone:
            user_obj = (
                User.objects.filter(email__startswith=f"{clean_phone}@").first()
                or User.objects.filter(username=clean_phone).first()
            )
            if not user_obj and hasattr(User, "phone_number"):
                user_obj = User.objects.filter(phone_number=clean_phone).first()

        if not user_obj:
            messages.error(request, "এই মোবাইল নম্বর বা ইমেইল দিয়ে কোনো অ্যাকাউন্ট পাওয়া যায়নি।")
            return redirect("users:password_reset")

        # 1. If mobile number and Tenant SMS gateway is enabled, send 6-digit OTP
        is_phone_login = clean_phone and "@" not in identifier
        sms_setting = TenantSMSSetting.objects.filter(tenant=tenant, is_enabled=True).first() if tenant else None
        if is_phone_login and sms_setting:
            otp = f"{secrets.randbelow(900000) + 100000}"
            request.session["pwd_reset_otp"] = {
                "user_id": user_obj.id,
                "otp": otp,
                "expires_at": time.time() + 600,
                "phone": clean_phone,
            }
            academy_name = tenant.name if tenant else "Academy"
            sms_setting.send_sms(
                clean_phone,
                f"{academy_name}: আপনার পাসওয়ার্ড রিসেট OTP কোড হলো {otp}। কোডটি ১০ মিনিট কার্যকর থাকবে।",
            )
            messages.success(request, f"আপনার {clean_phone} নম্বরে ৬ ডিজিটের OTP পাঠানো হয়েছে।")
            return redirect("users:password_reset_otp_verify")

        # 2. If email address (not synthetic @student.academy), send reset link via email
        if "@" in user_obj.email and not user_obj.email.endswith("@student.academy"):
            uid = urlsafe_base64_encode(force_bytes(user_obj.pk))
            token = default_token_generator.make_token(user_obj)
            reset_url = request.build_absolute_uri(
                reverse("users:password_reset_confirm", kwargs={"uidb64": uid, "token": token})
            )
            academy_name = tenant.name if tenant else "Academy"
            send_mail(
                subject=f"{academy_name} - পাসওয়ার্ড রিসেট লিংক",
                message=f"আসসালামু আলাইকুম,\n\nআপনার পাসওয়ার্ড রিসেট করতে নিচের লিংকে ক্লিক করুন:\n{reset_url}\n\nধন্যবাদ,\n{academy_name}",
                from_email=getattr(settings, "DEFAULT_FROM_EMAIL", "noreply@webkoders.com"),
                recipient_list=[user_obj.email],
                fail_silently=True,
            )
            messages.success(request, f"আপনার ইমেইল ({user_obj.email})-এ পাসওয়ার্ড রিসেট লিংক পাঠানো হয়েছে। ইনবক্স বা স্প্যাম ফোল্ডার চেক করুন।")
            return redirect("users:login")

        messages.warning(
            request,
            "SMS গেটওয়ে চালু না থাকায় স্বয়ংক্রিয় OTP পাঠানো যায়নি। অনুগ্রহ করে একাডেমি অ্যাডমিনের সাথে যোগাযোগ করুন অথবা ইমেইল ব্যবহার করুন।",
        )
        return redirect("users:password_reset")

    return render(request, "users/password_reset.html", {"tenant": tenant})


def password_reset_otp_verify_view(request):
    """Verify SMS OTP and set a new password."""
    tenant = getattr(request, "tenant", None)
    otp_data = request.session.get("pwd_reset_otp")
    if not otp_data:
        messages.error(request, "পাসওয়ার্ড রিসেট সেশন পাওয়া যায়নি। আবার চেষ্টা করুন।")
        return redirect("users:password_reset")

    if request.method == "POST":
        entered_otp = request.POST.get("otp", "").strip()
        new_pass = request.POST.get("new_password", "")
        confirm_pass = request.POST.get("confirm_password", "")

        if time.time() > otp_data.get("expires_at", 0):
            request.session.pop("pwd_reset_otp", None)
            messages.error(request, "OTP কোডের মেয়াদ শেষ হয়ে গেছে। অনুগ্রহ করে আবার কোড পাঠান।")
            return redirect("users:password_reset")

        if entered_otp != otp_data.get("otp"):
            messages.error(request, "ভুল OTP কোড! অনুগ্রহ করে সঠিক কোড লিখুন।")
            return redirect("users:password_reset_otp_verify")

        if len(new_pass) < 4 or new_pass != confirm_pass:
            messages.error(request, "পাসওয়ার্ড দুটি মেলেনি অথবা কমপক্ষে ৪ অক্ষরের হতে হবে।")
            return redirect("users:password_reset_otp_verify")

        User = get_user_model()
        user_obj = User.objects.filter(id=otp_data.get("user_id")).first()
        if user_obj:
            user_obj.set_password(new_pass)
            user_obj.save()
            request.session.pop("pwd_reset_otp", None)
            messages.success(request, "পাসওয়ার্ড সফলভাবে পরিবর্তন হয়েছে! এখন নতুন পাসওয়ার্ড দিয়ে লগইন করুন।")
            return redirect("users:login")

    return render(
        request,
        "users/password_reset_confirm.html",
        {"tenant": tenant, "is_otp_mode": True, "phone": otp_data.get("phone", "")},
    )


def password_reset_confirm_view(request, uidb64, token):
    """Set new password from email reset link."""
    tenant = getattr(request, "tenant", None)
    User = get_user_model()
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user_obj = User.objects.get(pk=uid)
    except Exception:
        user_obj = None

    valid_link = user_obj is not None and default_token_generator.check_token(user_obj, token)
    if not valid_link:
        messages.error(request, "পাসওয়ার্ড রিসেট লিংকটি অবৈধ বা মেয়াদোত্তীর্ণ। আবার চেষ্টা করুন।")
        return redirect("users:password_reset")

    if request.method == "POST":
        new_pass = request.POST.get("new_password", "")
        confirm_pass = request.POST.get("confirm_password", "")
        if len(new_pass) < 4 or new_pass != confirm_pass:
            messages.error(request, "পাসওয়ার্ড দুটি মেলেনি অথবা কমপক্ষে ৪ অক্ষরের হতে হবে।")
        else:
            user_obj.set_password(new_pass)
            user_obj.save()
            messages.success(request, "পাসওয়ার্ড সফলভাবে পরিবর্তন হয়েছে! এখন নতুন পাসওয়ার্ড দিয়ে লগইন করুন।")
            return redirect("users:login")

    return render(request, "users/password_reset_confirm.html", {"tenant": tenant, "is_otp_mode": False})



