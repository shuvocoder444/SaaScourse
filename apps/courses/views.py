import re
import urllib.parse
import uuid
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.http import Http404, HttpResponse, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify


def clean_unquoted_slug(slug_str: str) -> str:
    """



    Safely decodes single or double URL/percent-encoded slugs



    (e.g., %25E0%25A6%25AC... -> %E0%A6%AC... -> বল-১ম-পতর-সনর-তর-2).



    """

    if not slug_str:
        return ""

    val = str(slug_str)

    for _ in range(3):
        if "%" in val:
            val = urllib.parse.unquote(val)

        else:
            break

    return val


def bangla_slugify(text: str) -> str:
    """



    Unicode-aware slugifier that fully preserves Bengali vowel signs (কার: া, ি, ী, ু, ূ, ৃ, ে, ৈ, ো, ৌ),



    virama (হসন্ত: ্ for যুক্তবর্ণ), nukta, hasanta, etc., preventing title corruption.



    """

    if not text:
        return ""

    import unicodedata

    text = str(text).strip()

    text = unicodedata.normalize("NFKC", text)

    # Remove unwanted punctuation while preserving word chars and Bengali Unicode block \u0980-\u09FF

    text = re.sub(r"[^\w\s\u0980-\u09FF-]", "", text)

    text = re.sub(r"[\s_]+", "-", text)

    text = re.sub(r"-+", "-", text)

    return text.strip("-_")


def get_slug_variants(slug_str: str) -> list[str]:
    """



    Returns a deduplicated list of candidate slugs: clean decoded, raw, quoted,



    and both unicode-preserving and legacy-normalized variants so old and new links both work.



    """

    cleaned = clean_unquoted_slug(slug_str)

    variants = {
        cleaned,
        str(slug_str),
        urllib.parse.quote(cleaned),
        bangla_slugify(cleaned),
        slugify(cleaned, allow_unicode=True),
    }

    return [v for v in variants if v]


def get_og_image_data_for_exam(request, exam, tenant):
    """



    Resolves the best absolute HTTPS image URL and MIME type for Open Graph and WhatsApp link previews.



    Priority: exam thumbnail -> parent group thumbnail -> tenant banner -> tenant logo -> educational default.



    """

    og_image_url = ""

    if exam.thumbnail:
        og_image_url = request.build_absolute_uri(exam.thumbnail.url)

    elif exam.thumbnail_url:
        og_image_url = exam.thumbnail_url

    else:
        grp = exam.groups.filter(thumbnail__isnull=False).exclude(thumbnail="").first()

        if grp and grp.thumbnail:
            og_image_url = request.build_absolute_uri(grp.thumbnail.url)

        elif grp and grp.thumbnail_url:
            og_image_url = grp.thumbnail_url

        elif tenant and tenant.get_banner_url:
            b_url = tenant.get_banner_url

            og_image_url = (
                b_url if b_url.startswith("http") else request.build_absolute_uri(b_url)
            )

        elif tenant and tenant.get_logo_url:
            l_url = tenant.get_logo_url

            og_image_url = (
                l_url if l_url.startswith("http") else request.build_absolute_uri(l_url)
            )

        else:
            og_image_url = "https://images.unsplash.com/photo-1434030216411-0b793f4b4173?w=1200&h=630&fit=crop&q=80"

    og_image_type = (
        "image/png" if og_image_url.lower().endswith(".png") else "image/jpeg"
    )

    return og_image_url, og_image_type


def get_og_image_data_for_group(request, group, tenant):
    """



    Resolves the best absolute HTTPS image URL and MIME type for ExamGroup Open Graph and WhatsApp previews.



    Priority: group thumbnail -> child exam thumbnail -> tenant banner -> tenant logo -> educational default.



    """

    og_image_url = ""

    if group.thumbnail:
        og_image_url = request.build_absolute_uri(group.thumbnail.url)

    elif group.thumbnail_url:
        og_image_url = group.thumbnail_url

    else:
        e = group.exams.filter(thumbnail__isnull=False).exclude(thumbnail="").first()

        if e and e.thumbnail:
            og_image_url = request.build_absolute_uri(e.thumbnail.url)

        elif tenant and tenant.get_banner_url:
            b_url = tenant.get_banner_url

            og_image_url = (
                b_url if b_url.startswith("http") else request.build_absolute_uri(b_url)
            )

        elif tenant and tenant.get_logo_url:
            l_url = tenant.get_logo_url

            og_image_url = (
                l_url if l_url.startswith("http") else request.build_absolute_uri(l_url)
            )

        else:
            og_image_url = "https://images.unsplash.com/photo-1434030216411-0b793f4b4173?w=1200&h=630&fit=crop&q=80"

    og_image_type = (
        "image/png" if og_image_url.lower().endswith(".png") else "image/jpeg"
    )

    return og_image_url, og_image_type


from apps.courses.mcq_importer import (
    generate_exam_csv,
    generate_exam_json,
    generate_exam_txt,
    map_letter_to_bengali_option,
    parse_uploaded_file_or_text,
    to_bengali_numeral,
)
from apps.courses.models import (
    AcademyBatch,
    BlogPost,
    Book,
    BookOrder,
    ChatbotFAQ,
    ChatbotLead,
    ChatbotProfile,
    ClassRoutine,
    ClubComment,
    ClubLike,
    ClubMembership,
    ClubPost,
    Coupon,
    Course,
    Enrollment,
    Exam,
    ExamAttempt,
    ExamCategory,
    ExamGroup,
    ExamGroupEnrollment,
    ExamQuestion,
    FeedComment,
    FeedLike,
    FeedPost,
    FinancialLedger,
    FreeResource,
    Lesson,
    LessonProgress,
    LiveClassSession,
    MasterMCQ,
    MCQCategory,
    Module,
    PresetExam,
    QuestionSubject,
    StudentClub,
    StudentInvoice,
    StudentResult,
    SupportChatMessage,
    SupportThread,
)
from apps.tenants.models import SubscriptionPlan, TenantSubscription
from apps.users.models import TenantMembership


def course_list(request):
    """



    Frontend catalog of all published courses for the current tenant.



    Query is automatically scoped by TenantManager!



    """

    tenant = getattr(request, "tenant", None)
    search_query = request.GET.get("q", "").strip()
    price_filter = request.GET.get("price", "all").strip()
    sort_by = request.GET.get("sort", "newest").strip()

    if tenant:
        courses_qs = (
            Course.objects.filter(status=Course.Status.PUBLISHED)
            .select_related("instructor", "tenant")
            .prefetch_related("enrollments", "modules")
        )
        showcase_academies = []
    else:
        from apps.tenants.models import Tenant

        courses_qs = (
            Course.objects.filter(
                status=Course.Status.PUBLISHED, tenant__is_active=True
            )
            .select_related("instructor", "tenant")
            .prefetch_related("enrollments", "modules")
        )

        showcase_academies = list(
            Tenant.objects.filter(is_active=True).order_by("-created_at")[:12]
        )
        for ac in showcase_academies:
            ac.external_url = ac.get_storefront_url(request)
            ac.course_count = Course.objects.filter(
                tenant=ac, status=Course.Status.PUBLISHED
            ).count()

    if search_query:
        courses_qs = courses_qs.filter(
            Q(title__icontains=search_query) | Q(description__icontains=search_query)
        )
    if price_filter == "free":
        courses_qs = courses_qs.filter(is_free=True)
    elif price_filter == "paid":
        courses_qs = courses_qs.filter(is_free=False)

    if sort_by == "popular":
        courses_qs = courses_qs.annotate(enroll_total=Count("enrollments")).order_by(
            "-enroll_total", "-created_at"
        )
    elif sort_by == "price_low":
        courses_qs = courses_qs.order_by("price", "-created_at")
    else:
        courses_qs = courses_qs.order_by("-created_at")

    from django.core.paginator import Paginator

    paginator = Paginator(courses_qs, 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    if not tenant:
        for c in page_obj:
            base_url = c.tenant.get_storefront_url(request).rstrip("/")
            c.external_academy_url = base_url
            c.external_course_url = f"{base_url}/courses/{c.slug}/"

    courses = page_obj

    enrolled_course_ids = set()

    if request.user.is_authenticated and tenant:
        enrolled_course_ids = set(
            Enrollment.objects.filter(
                tenant=tenant,
                user=request.user,
                status=Enrollment.Status.ACTIVE,
            ).values_list("course_id", flat=True)
        )

    return render(
        request,
        "courses/frontend/list.html",
        {
            "courses": courses,
            "page_obj": page_obj,
            "showcase_academies": showcase_academies,
            "categories": ExamCategory.objects.all().order_by("order", "id"),
            "enrolled_course_ids": enrolled_course_ids,
            "search_query": search_query,
            "price_filter": price_filter,
            "sort_by": sort_by,
        },
    )


def course_detail(request, slug):
    """Frontend detailed curriculum syllabus for a course."""

    slug_variants = get_slug_variants(slug)

    course = get_object_or_404(
        Course.objects.prefetch_related("modules__lessons").select_related(
            "instructor", "tenant"
        ),
        slug__in=slug_variants,
    )

    tenant = getattr(request, "tenant", None) or course.tenant

    progress_data = course.get_user_progress(request.user)

    first_lesson = (
        Lesson.objects.filter(module__course=course)
        .order_by("module__order", "order")
        .first()
    )

    is_enrolled = False

    is_admin_or_instructor = False

    if request.user.is_authenticated:
        if (
            request.user.is_superuser
            or (tenant and tenant.owner == request.user)
            or course.instructor == request.user
        ):
            is_enrolled = True

            is_admin_or_instructor = True

        else:
            is_enrolled = Enrollment.objects.filter(
                tenant=tenant,
                user=request.user,
                course=course,
                status=Enrollment.Status.ACTIVE,
            ).exists()

    # Handle 1-Click Free Enrollment directly from single course page

    if request.method == "POST" and request.POST.get("action") == "free_enroll":
        if not request.user.is_authenticated:
            messages.info(
                request,
                "ফ্রি কোর্সে এনরোল করার জন্য অনুগ্রহ করে প্রথমে লগইন করুন বা অ্যাকাউন্ট খুলুন।",
            )

            return redirect(f"/login/?next={request.path}")

        if course.is_free:
            TenantMembership.objects.get_or_create(
                tenant=tenant,
                user=request.user,
                defaults={"role": TenantMembership.Role.STUDENT, "is_active": True},
            )

            enrollment, _ = Enrollment.objects.get_or_create(
                tenant=tenant,
                user=request.user,
                course=course,
                defaults={"status": Enrollment.Status.ACTIVE},
            )

            if enrollment.status != Enrollment.Status.ACTIVE:
                enrollment.status = Enrollment.Status.ACTIVE

                enrollment.save()

            # Record zero-amount invoice

            invoice_no = f"INV-{uuid.uuid4().hex[:8].upper()}"

            StudentInvoice.objects.get_or_create(
                tenant=tenant,
                student=request.user,
                item_title=f"Free Course: {course.title}",
                defaults={
                    "invoice_no": invoice_no,
                    "amount": 0,
                    "payment_method": "Free Enrollment",
                    "transaction_id": f"FREE-{uuid.uuid4().hex[:6].upper()}",
                    "status": "PAID",
                },
            )

            messages.success(
                request,
                f"🎉 অভিনন্দন! '{course.title}' কোর্সে আপনার ফ্রি এনরোলমেন্ট সফল হয়েছে। সব ক্লাস আনলক করা হয়েছে!",
            )

            if first_lesson:
                return redirect(
                    "courses:player",
                    course_slug=course.slug,
                    lesson_slug=first_lesson.slug,
                )

            return redirect("courses:detail", slug=course.slug)

    total_lessons_count = sum(m.lessons.count() for m in course.modules.all())

    total_duration_minutes = sum(
        sum(l.duration_minutes for l in m.lessons.all()) for m in course.modules.all()
    )

    total_duration_hours = (
        round(total_duration_minutes / 60, 1) if total_duration_minutes > 0 else 0
    )

    return render(
        request,
        "courses/frontend/detail.html",
        {
            "course": course,
            "current_tenant": tenant,
            "progress_data": progress_data,
            "first_lesson": first_lesson,
            "is_enrolled": is_enrolled,
            "is_admin_or_instructor": is_admin_or_instructor,
            "total_lessons_count": total_lessons_count,
            "total_duration_minutes": total_duration_minutes,
            "total_duration_hours": total_duration_hours,
        },
    )


def course_checkout_view(request, slug):
    """



    Seamless Course Checkout and Instant Enrollment Portal:



    - If user is authenticated: enrolls immediately or confirms payment.



    - If user is a new student (signup mode): automatically creates User account (role STUDENT),



      logs in, enrolls in course, creates paid StudentInvoice, and redirects to the player.



    - If existing student (login mode): validates credentials, logs in, enrolls, and redirects to player.



    """

    course = get_object_or_404(
        Course.objects.select_related("tenant", "instructor"),
        slug=slug,
    )

    tenant = getattr(request, "tenant", None) or course.tenant

    # If already logged in and enrolled, jump straight to player

    if request.user.is_authenticated:
        is_enrolled = Enrollment.objects.filter(
            tenant=tenant,
            user=request.user,
            course=course,
            status=Enrollment.Status.ACTIVE,
        ).exists()

        if is_enrolled:
            first_lesson = (
                Lesson.objects.filter(module__course=course)
                .order_by("module__order", "order")
                .first()
            )

            if first_lesson:
                return redirect(
                    "courses:player",
                    course_slug=course.slug,
                    lesson_slug=first_lesson.slug,
                )

            return redirect("courses:detail", slug=course.slug)

    if request.method == "POST":
        user = request.user if request.user.is_authenticated else None

        if not user:
            checkout_mode = request.POST.get("checkout_mode", "signup")

            identifier = request.POST.get("identifier", "").strip()

            password = request.POST.get("password", "").strip()

            full_name = request.POST.get("full_name", "").strip()

            if not identifier or not password:
                messages.error(
                    request, "অনুগ্রহ করে মোবাইল নম্বর/ইমেইল এবং পাসওয়ার্ড প্রদান করুন।"
                )

                return render(
                    request,
                    "courses/frontend/checkout.html",
                    {"course": course, "identifier": identifier},
                )

            # Format email identifier

            if "@" in identifier:
                email = identifier.lower()

            else:
                clean_phone = re.sub(r"[^0-9+]", "", identifier)

                email = f"{clean_phone}@student.academy"

            User = get_user_model()

            if checkout_mode == "login":
                user = authenticate(request, email=email, password=password)

                if not user:
                    messages.error(
                        request,
                        "মোবাইল/ইমেইল অথবা পাসওয়ার্ড সঠিক নয়। অনুগ্রহ করে পুনরায় চেষ্টা করুন।",
                    )

                    return render(
                        request,
                        "courses/frontend/checkout.html",
                        {
                            "course": course,
                            "identifier": identifier,
                            "prompt_login": True,
                        },
                    )

                login(request, user)

            else:
                # Signup Mode

                if User.objects.filter(email=email).exists():
                    messages.info(
                        request,
                        "এই মোবাইল/ইমেইলে ইতিমধ্যে একটি অ্যাকাউন্ট রয়েছে। অনুগ্রহ করে পাসওয়ার্ড দিয়ে লগইন করুন।",
                    )

                    return render(
                        request,
                        "courses/frontend/checkout.html",
                        {
                            "course": course,
                            "identifier": identifier,
                            "prompt_login": True,
                        },
                    )
                institution_name = request.POST.get("institution_name", "").strip()
                ssc_year = request.POST.get("ssc_year", "").strip()
                hsc_year = request.POST.get("hsc_year", "").strip()
                gender = request.POST.get("gender", "").strip()
                confirm_password = request.POST.get("confirm_password", "").strip()

                if confirm_password and password != confirm_password:
                    messages.error(
                        request, "পাসওয়ার্ড দুটি মিলছে না! অনুগ্রহ করে সঠিক পাসওয়ার্ড দিন।"
                    )
                    return render(
                        request,
                        "courses/frontend/checkout.html",
                        {"course": course, "identifier": identifier},
                    )

                name_parts = full_name.split(" ", 1)
                first_name = name_parts[0] if name_parts else "Student"
                last_name = name_parts[1] if len(name_parts) > 1 else ""

                user = User.objects.create_user(
                    email=email,
                    password=password,
                    first_name=first_name,
                    last_name=last_name,
                    phone_number=clean_phone if "@" not in identifier else "",
                    institution_name=institution_name,
                    ssc_year=ssc_year,
                    hsc_year=hsc_year,
                    gender=gender,
                )

                login(request, user)

        # 1. Ensure TenantMembership (Role: STUDENT)

        TenantMembership.objects.get_or_create(
            tenant=tenant,
            user=user,
            defaults={"role": TenantMembership.Role.STUDENT, "is_active": True},
        )
        # If paid course, route to active payment method (QR Code or Online Gateway)
        if not course.is_free and (course.price or 0) > 0:
            from apps.payments.models import PaymentOrder
            from apps.payments.services import GatewayError, create_gateway_checkout

            t_branding = (tenant.branding or {}) if tenant else {}
            gateway_active = bool(
                t_branding.get("gateway_enabled", True) and t_branding.get("gateway_api_key")
            )
            qr_active = bool(
                t_branding.get("qr_payment_enabled") and t_branding.get("qr_payment_image_url")
            )
            selected_method = request.POST.get("payment_method", "").strip()

            if not gateway_active and not qr_active:
                phone = t_branding.get("contact_phone") or t_branding.get("whatsapp_number") or ""
                messages.error(
                    request,
                    f"এই মুহূর্তে অনলাইন পেমেন্ট মাধ্যম বন্ধ আছে। ভর্তির জন্য যোগাযোগ করুন: {phone}",
                )
                return render(
                    request,
                    "courses/frontend/checkout.html",
                    {"course": course, "identifier": identifier, "current_tenant": tenant},
                )

            order = PaymentOrder.objects.create(
                tenant=tenant,
                user=user,
                order_type=PaymentOrder.OrderType.COURSE,
                course=course,
                amount=course.price,
                customer_name=user.get_full_name() or user.username,
                customer_phone=getattr(user, "phone_number", "") or identifier,
                customer_email=user.email,
            )

            if selected_method == "qr" or (qr_active and not gateway_active):
                return redirect(f"/payments/pay/{order.pk}/?method=qr")

            try:
                invoice = create_gateway_checkout(order)
                order.gateway_reference = invoice.get("reference_id", "")
                order.gateway_checkout_url = invoice.get("checkout_url", "")
                order.save(update_fields=["gateway_reference", "gateway_checkout_url"])
                return redirect(invoice["checkout_url"])
            except GatewayError as exc:
                if qr_active:
                    return redirect(f"/payments/pay/{order.pk}/?method=qr")
                messages.error(request, f"পেমেন্ট গেটওয়েতে সংযোগ করা যায়নি: {exc!s}")
                return render(
                    request,
                    "courses/frontend/checkout.html",
                    {"course": course, "identifier": identifier, "current_tenant": tenant},
                )

        # 2. Ensure Enrollment is ACTIVE (Free Course)
        enrollment, _ = Enrollment.objects.get_or_create(
            tenant=tenant,
            user=user,
            course=course,
            defaults={"status": Enrollment.Status.ACTIVE},
        )

        if enrollment.status != Enrollment.Status.ACTIVE:
            enrollment.status = Enrollment.Status.ACTIVE

            enrollment.save()

        # 3. Create StudentInvoice

        payment_method = request.POST.get("payment_method", "bKash Online")

        trx_id = (
            request.POST.get("trx_id", "").strip()
            or f"TRX{timezone.now().strftime('%Y%m%d%H%M%S')}"
        )

        invoice_no = f"INV-{uuid.uuid4().hex[:8].upper()}"

        amount = 0 if course.is_free else (course.price or 0)

        StudentInvoice.objects.create(
            tenant=tenant,
            student=user,
            invoice_no=invoice_no,
            item_title=f"Course: {course.title}",
            amount=amount,
            payment_method=payment_method,
            transaction_id=trx_id,
            status="PAID",
        )

        messages.success(
            request, f"🎉 অভিনন্দন! '{course.title}' কোর্সে আপনার ভর্তি সফল হয়েছে।"
        )

        first_lesson = (
            Lesson.objects.filter(module__course=course)
            .order_by("module__order", "order")
            .first()
        )

        if first_lesson:
            return redirect(
                "courses:player", course_slug=course.slug, lesson_slug=first_lesson.slug
            )

        return redirect("courses:detail", slug=course.slug)

    return render(
        request,
        "courses/frontend/checkout.html",
        {
            "course": course,
            "current_tenant": tenant,
        },
    )


def lesson_player_view(request, course_slug, lesson_slug):
    """



    Main Course Player view.



    - If standard HTTP GET -> renders full player shell with responsive collapsible sidebar.



    - If HTMX GET -> renders only player_content.html partial with HX-Push-Url.



    - Protects lessons: redirects non-enrolled guests/students to checkout if lesson is not preview.



    """

    course_slug_variants = get_slug_variants(course_slug)

    lesson_slug_variants = get_slug_variants(lesson_slug)

    course = get_object_or_404(
        Course.objects.prefetch_related("modules__lessons").select_related(
            "tenant", "instructor"
        ),
        slug__in=course_slug_variants,
    )

    lesson = get_object_or_404(
        Lesson.objects.select_related("module__course"),
        module__course=course,
        slug__in=lesson_slug_variants,
    )

    tenant = getattr(request, "tenant", None) or course.tenant

    # Access Authorization Check:

    # 1. Preview lessons are freely viewable.

    # 2. All other lessons (Free OR Paid) REQUIRE user authentication & active enrollment!

    is_authorized = False

    if lesson.is_preview:
        is_authorized = True

    elif request.user.is_authenticated:
        if (
            request.user.is_superuser
            or request.user.is_staff
            or (course.tenant and course.tenant.owner == request.user)
            or course.instructor == request.user
        ):
            is_authorized = True

        else:
            membership = (
                TenantMembership.objects.unscoped()
                .filter(tenant=tenant, user=request.user)
                .first()
            )

            if (
                membership
                and membership.role
                in [TenantMembership.Role.ADMIN, TenantMembership.Role.INSTRUCTOR]
            ) or Enrollment.objects.filter(
                tenant=tenant,
                user=request.user,
                course=course,
                status=Enrollment.Status.ACTIVE,
            ).exists():
                is_authorized = True

    if not is_authorized:
        if course.is_free:
            messages.info(
                request,
                f"'{course.title}' একটি ফ্রি কোর্স! সম্পূর্ণ ক্লাসগুলো দেখতে অনুগ্রহ করে প্রথমে ফ্রিতে এনরোল করুন।",
            )

            return redirect("courses:checkout", slug=course.slug)

        else:
            messages.warning(
                request,
                f"'{course.title}' কোর্সের এই ক্লাসটি লক করা। ক্লাসটি আনলক করতে অনুগ্রহ করে ভর্তি সম্পূর্ণ করুন।",
            )

            return redirect("courses:checkout", slug=course.slug)

    progress_data = course.get_user_progress(request.user)

    next_lesson = lesson.get_next_lesson()

    prev_lesson = lesson.get_previous_lesson()

    progress = None

    if request.user.is_authenticated:
        progress, _ = LessonProgress.objects.get_or_create(
            user=request.user,
            lesson=lesson,
            defaults={"is_completed": False},
        )

    # Supplementary tab content

    announcements = FeedPost.objects.filter(tenant=tenant).order_by("-created_at")[:6]

    if not announcements.exists():
        announcements = BlogPost.objects.filter(tenant=tenant).order_by("-created_at")[
            :6
        ]

    pdf_resources = FreeResource.objects.filter(tenant=tenant).order_by("-created_at")[
        :10
    ]

    exams = Exam.objects.filter(tenant=tenant).order_by("-created_at")[:10]

    context = {
        "course": course,
        "lesson": lesson,
        "next_lesson": next_lesson,
        "prev_lesson": prev_lesson,
        "progress_data": progress_data,
        "progress": progress,
        "announcements": announcements,
        "pdf_resources": pdf_resources,
        "exams": exams,
    }

    if request.headers.get("HX-Request"):
        response = render(
            request, "courses/frontend/partials/player_content.html", context
        )

        response["HX-Push-Url"] = reverse(
            "courses:player",
            kwargs={"course_slug": course.slug, "lesson_slug": lesson.slug},
        )

        return response

    return render(request, "courses/frontend/player.html", context)


def complete_and_next_lesson(request, lesson_id):
    """



    HTMX POST endpoint:



    1. Marks the current lesson as completed.



    2. Retrieves the next lesson in curriculum order.



    3. Returns new player_content.html with out-of-band updates (hx-swap-oob) for:



       - Sidebar progress percentage bar



       - Sidebar completed checkmark icon



    4. Pushes new lesson URL via HX-Push-Url header.



    """

    if not request.user.is_authenticated:
        return HttpResponseForbidden("Authentication required to save course progress.")

    current_lesson = get_object_or_404(
        Lesson.objects.select_related("module__course"),
        id=lesson_id,
    )

    course = current_lesson.module.course

    # 1. Update progress

    progress, _ = LessonProgress.objects.get_or_create(
        user=request.user,
        lesson=current_lesson,
    )

    progress.is_completed = True

    progress.completed_at = timezone.now()

    progress.save()

    # 2. Get next lesson and updated course completion percentage

    next_lesson = current_lesson.get_next_lesson()

    progress_data = course.get_user_progress(request.user)

    if next_lesson:
        next_progress, _ = LessonProgress.objects.get_or_create(
            user=request.user,
            lesson=next_lesson,
            defaults={"is_completed": False},
        )

        context = {
            "course": course,
            "lesson": next_lesson,
            "next_lesson": next_lesson.get_next_lesson(),
            "prev_lesson": next_lesson.get_previous_lesson(),
            "progress_data": progress_data,
            "progress": next_progress,
            "completed_lesson_id": current_lesson.id,
            "just_completed": True,
        }

        response = render(
            request, "courses/frontend/partials/player_content.html", context
        )

        response["HX-Push-Url"] = reverse(
            "courses:player",
            kwargs={"course_slug": course.slug, "lesson_slug": next_lesson.slug},
        )

        return response

    # Course fully finished celebration

    context = {
        "course": course,
        "completed_lesson_id": current_lesson.id,
        "course_completed": True,
        "progress_data": progress_data,
    }

    return render(request, "courses/frontend/partials/player_content.html", context)


def toggle_lesson_progress(request, lesson_id):
    """



    HTMX endpoint to toggle completion status of a lesson without navigating away.



    """

    if not request.user.is_authenticated:
        return HttpResponseForbidden("Authentication required.")

    lesson = get_object_or_404(Lesson, id=lesson_id)

    progress, _ = LessonProgress.objects.get_or_create(
        user=request.user,
        lesson=lesson,
    )

    progress.is_completed = not progress.is_completed

    progress.completed_at = timezone.now() if progress.is_completed else None

    progress.save()

    course = lesson.module.course

    progress_data = course.get_user_progress(request.user)

    # Return updated button plus out-of-band updates for sidebar

    button_class = (
        "bg-emerald-600 hover:bg-emerald-700 text-white shadow-emerald-900/40"
        if progress.is_completed
        else "bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700"
    )

    button_text = "✓ Completed" if progress.is_completed else "Mark as Complete"

    html = f"""



    <button



        id="lesson-toggle-btn-{lesson.id}"



        hx-post="/courses/lessons/{lesson.id}/toggle-progress/"



        hx-swap="outerHTML"



        class="inline-flex items-center gap-2 px-5 py-2.5 rounded-xl text-sm font-semibold transition-all shadow-md {button_class}"



    >



        <span>{button_text}</span>



    </button>



    



    <!-- Out-of-band update for sidebar checkmark -->



    <span id="lesson-check-{lesson.id}" hx-swap-oob="true" class="w-5 h-5 flex items-center justify-center rounded-full text-xs {"bg-emerald-500/20 text-emerald-400 border border-emerald-500/30" if progress.is_completed else "bg-slate-800 text-slate-600 border border-slate-700"}">



        {"✓" if progress.is_completed else lesson.order}



    </span>







    <!-- Out-of-band update for progress bar -->



    <div id="course-progress-container" hx-swap-oob="true" class="space-y-1.5">



      <div class="flex items-center justify-between text-xs font-mono">



        <span class="text-slate-400">Curriculum Progress</span>



        <span class="text-emerald-400 font-bold">{progress_data["percent"]}%</span>



      </div>



      <div class="w-full bg-slate-800 rounded-full h-2 overflow-hidden">



        <div class="bg-gradient-to-r from-brand-primary to-emerald-400 h-2 rounded-full transition-all duration-500" style="width: {progress_data["percent"]}%"></div>



      </div>



    </div>



    """

    return HttpResponse(html)


@login_required
def instructor_course_dashboard(request):
    """



    Backend studio dashboard for the active tenant creator/instructor.



    Displays course catalog, subscription limit meter, academy analytics,



    and supports full in-studio Course Create, Edit, and Delete actions.



    """

    tenant = getattr(request, "tenant", None)

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    if request.method == "POST":
        action = request.POST.get("action")

        # 1. Create Course

        if action == "create_course":
            title = request.POST.get("title", "").strip()

            instructor_name = request.POST.get("instructor_name", "").strip()

            description = request.POST.get("description", "").strip()

            intro_video_url = request.POST.get("intro_video_url", "").strip()

            price = request.POST.get("price", "0") or "0"

            is_free = (
                request.POST.get("is_free") == "on"
                or request.POST.get("is_free") == "true"
            )

            status = request.POST.get("status", Course.Status.PUBLISHED)

            if title:
                base_slug = (
                    slugify(title) or f"course-{int(timezone.now().timestamp())}"
                )

                slug = base_slug

                counter = 1

                while Course.objects.filter(slug=slug).exists():
                    slug = f"{base_slug}-{counter}"

                    counter += 1

                course = Course.objects.create(
                    tenant=tenant,
                    instructor=request.user,
                    instructor_name=instructor_name,
                    title=title,
                    slug=slug,
                    description=description,
                    intro_video_url=intro_video_url,
                    price=0.00 if is_free else price,
                    is_free=is_free,
                    status=status,
                )

                if "thumbnail" in request.FILES:
                    course.thumbnail = request.FILES["thumbnail"]

                    course.save(update_fields=["thumbnail"])

                # Create default 1st Module

                Module.objects.create(
                    tenant=tenant,
                    course=course,
                    title="মডিউল ০১: পরিচিতি ও বেসিক শুরু",
                    description="কোর্সের প্রাথমিক আলোচনা ও মৌলিক ধারণা",
                    order=1,
                )

                messages.success(
                    request,
                    f"কোর্স '{title}' সফলভাবে তৈরি হয়েছে! এখন কারিকুলাম ও লেসন যুক্ত করুন।",
                )

                return redirect(
                    reverse(
                        "courses:course_curriculum", kwargs={"course_id": course.id}
                    )
                )

        # 2. Update Course

        elif action == "update_course":
            course_id = request.POST.get("course_id")

            course = get_object_or_404(Course, id=course_id)

            course.title = request.POST.get("title", course.title).strip()

            course.instructor_name = request.POST.get(
                "instructor_name", course.instructor_name
            ).strip()

            course.description = request.POST.get(
                "description", course.description
            ).strip()

            course.intro_video_url = request.POST.get(
                "intro_video_url", course.intro_video_url
            ).strip()

            is_free = (
                request.POST.get("is_free") == "on"
                or request.POST.get("is_free") == "true"
            )

            course.is_free = is_free

            course.price = (
                0.00 if is_free else (request.POST.get("price", course.price) or 0)
            )

            course.status = request.POST.get("status", course.status)

            if "thumbnail" in request.FILES:
                course.thumbnail = request.FILES["thumbnail"]

            course.save()

            messages.success(request, f"কোর্স '{course.title}' সফলভাবে আপডেট করা হয়েছে!")

            return redirect(f"{request.path}?tab=courses")

        # 3. Delete Course

        elif action == "delete_course":
            course_id = request.POST.get("course_id")

            course = get_object_or_404(Course, id=course_id)

            course_title = course.title

            course.delete()

            messages.success(request, f"কোর্স '{course_title}' সফলভাবে মুছে ফেলা হয়েছে।")

            return redirect(f"{request.path}?tab=courses")

        # 4. Add Financial Ledger Entry (Income / Expense)

        elif action == "add_transaction":
            title = request.POST.get("title", "").strip()

            tx_type = request.POST.get(
                "transaction_type", FinancialLedger.TransactionType.INCOME
            )

            category = request.POST.get("category", FinancialLedger.Category.COURSE_FEE)

            amount = request.POST.get("amount", "0") or "0"

            payment_method = request.POST.get("payment_method", "bKash").strip()

            reference_no = request.POST.get("reference_no", "").strip()

            notes = request.POST.get("notes", "").strip()

            tx_date = request.POST.get("transaction_date") or timezone.now().date()

            if title and float(amount) > 0:
                FinancialLedger.objects.create(
                    tenant=tenant,
                    title=title,
                    transaction_type=tx_type,
                    category=category,
                    amount=amount,
                    payment_method=payment_method,
                    reference_no=reference_no,
                    notes=notes,
                    transaction_date=tx_date,
                )

                type_bn = (
                    "আয়" if tx_type == FinancialLedger.TransactionType.INCOME else "ব্যয়"
                )

                messages.success(
                    request, f"নতুন {type_bn} এন্ট্রি (৳{amount}) সফলভাবে লেজারে যুক্ত হয়েছে!"
                )

            return redirect(f"{request.path}?tab=finance")

        # 5. Delete Financial Ledger Entry

        elif action == "delete_transaction":
            tx_id = request.POST.get("transaction_id")

            FinancialLedger.objects.filter(tenant=tenant, id=tx_id).delete()

            messages.success(request, "লেনদেন রেকর্ডটি সফলভাবে মুছে ফেলা হয়েছে।")

            return redirect(f"{request.path}?tab=finance")

        # 6. Schedule Live Online Class

        elif action == "schedule_live_class":
            title = request.POST.get("title", "").strip()

            course_id = request.POST.get("course_id")

            platform = request.POST.get("platform", LiveClassSession.Platform.ZOOM)

            meeting_url = request.POST.get("meeting_url", "").strip()

            meeting_id = request.POST.get("meeting_id", "").strip()

            passcode = request.POST.get("passcode", "").strip()

            instructor_name = request.POST.get(
                "instructor_name", request.user.get_full_name() or "ইন্সট্রাক্টর"
            ).strip()

            scheduled_at = request.POST.get("scheduled_at")

            duration_minutes = int(request.POST.get("duration_minutes", 60) or 60)

            status = request.POST.get("status", LiveClassSession.Status.UPCOMING)

            course_obj = (
                Course.objects.filter(id=course_id).first() if course_id else None
            )

            if title and meeting_url and scheduled_at:
                LiveClassSession.objects.create(
                    tenant=tenant,
                    course=course_obj,
                    title=title,
                    platform=platform,
                    meeting_url=meeting_url,
                    meeting_id=meeting_id,
                    passcode=passcode,
                    instructor_name=instructor_name,
                    scheduled_at=scheduled_at,
                    duration_minutes=duration_minutes,
                    status=status,
                )

                messages.success(
                    request, f"নতুন লাইভ ক্লাস '{title}' সফলভাবে শিডিউল করা হয়েছে!"
                )

            return redirect(f"{request.path}?tab=live")

        # 7. Delete Live Online Class

        elif action == "delete_live_class":
            session_id = request.POST.get("session_id")

            LiveClassSession.objects.filter(tenant=tenant, id=session_id).delete()

            messages.success(request, "লাইভ ক্লাস শিডিউল মুছে ফেলা হয়েছে।")

            return redirect(f"{request.path}?tab=live")

        # 8. Renew or Upgrade SaaS Subscription

        elif action == "renew_subscription":
            plan_id = request.POST.get("plan_id")

            selected_plan = SubscriptionPlan.objects.filter(id=plan_id).first()

            if not selected_plan:
                messages.error(request, "অনুগ্রহ করে একটি সঠিক প্যাকেজ নির্বাচন করুন।")

                return redirect(f"{request.path}?tab=subscription")

            sub, _ = TenantSubscription.objects.get_or_create(
                tenant=tenant,
                defaults={
                    "plan": selected_plan,
                    "status": TenantSubscription.Status.ACTIVE,
                },
            )

            sub.plan = selected_plan

            sub.status = TenantSubscription.Status.ACTIVE

            # Extend 30 days from now

            sub.current_period_end = timezone.now() + timedelta(days=30)

            sub.trial_ends_at = None

            sub.save()

            payment_method = request.POST.get("payment_method", "bKash")

            reference_no = request.POST.get("reference_no", "").strip()

            # Record in Tenant Financial Ledger as an expense (server/software)

            FinancialLedger.objects.create(
                tenant=tenant,
                title=f"একাডেমি সাবস্ক্রিপশন প্যাকেজ রিনিউ ({selected_plan.name})",
                transaction_type=FinancialLedger.TransactionType.EXPENSE,
                category=FinancialLedger.Category.SERVER_SOFTWARE,
                amount=selected_plan.price_monthly,
                payment_method=payment_method,
                reference_no=reference_no or "SUB-PAID-INSTANT",
                notes=f"প্যাকেজ: {selected_plan.name}, মূল্য: ৳{selected_plan.price_monthly}, মেয়াদ: ৩০ দিন সফলভাবে বর্ধিত।",
                transaction_date=timezone.now().date(),
            )

            messages.success(
                request,
                f"🎉 অভিনন্দন! আপনার '{selected_plan.name}' সাবস্ক্রিপশন সফলভাবে সক্রিয় হয়েছে এবং ৩০ দিনের মেয়াদ যুক্ত হয়েছে।",
            )

            return redirect(f"{request.path}?tab=subscription")

        # 9. In-Dashboard Student Password Reset (No Django Admin needed)

        elif action == "reset_student_password":
            student_id = request.POST.get("student_id")

            new_password = request.POST.get("new_password", "").strip()

            if not student_id or not new_password:
                messages.error(request, "শিক্ষার্থী আইডি এবং নতুন পাসওয়ার্ড প্রদান করুন।")

                return redirect(f"{request.path}?tab=students")

            if len(new_password) < 6:
                messages.error(request, "পাসওয়ার্ড কমপক্ষে ৬ অক্ষরের হতে হবে।")

                return redirect(f"{request.path}?tab=students")

            # Verify student belongs to this academy/tenant

            User = get_user_model()

            membership = (
                TenantMembership.objects.unscoped()
                .filter(tenant=tenant, user_id=student_id)
                .select_related("user")
                .first()
            )
            student_user = membership.user if membership else None

            if not student_user:
                messages.error(request, "এই একাডেমিতে শিক্ষার্থী পাওয়া যায়নি।")

                return redirect(f"{request.path}?tab=students")

            student_user.set_password(new_password)

            student_user.save()

            messages.success(
                request,
                f"✅ শিক্ষার্থী '{student_user.get_full_name() or student_user.email}' এর পাসওয়ার্ড সফলভাবে আপডেট করা হয়েছে!",
            )

            return redirect(f"{request.path}?tab=students")

        # 10. In-Dashboard Update Student Enrollment Status

        elif action == "update_enrollment_status":
            enrollment_id = request.POST.get("enrollment_id")

            new_status = request.POST.get("status")

            enr = Enrollment.objects.filter(
                id=enrollment_id, course__tenant=tenant
            ).first()

            if enr and new_status in [
                Enrollment.Status.ACTIVE,
                Enrollment.Status.CANCELLED,
                Enrollment.Status.COMPLETED,
            ]:
                enr.status = new_status

                enr.save()

                messages.success(
                    request, f"শিক্ষার্থীর কোর্সের স্ট্যাটাস '{new_status}' এ পরিবর্তিত হয়েছে।"
                )

            return redirect(f"{request.path}?tab=students")

        # 11. In-Dashboard Manual Student Course Enrollment

        elif action == "manual_enroll_student":
            student_id = request.POST.get("student_id")

            course_id = request.POST.get("course_id")

            course_obj = Course.objects.filter(tenant=tenant, id=course_id).first()

            User = get_user_model()

            student_user = User.objects.filter(id=student_id).first()

            if course_obj and student_user:
                TenantMembership.objects.unscoped().get_or_create(
                    tenant=tenant,
                    user=student_user,
                    defaults={"role": TenantMembership.Role.STUDENT, "is_active": True},
                )

                enr, created = Enrollment.objects.get_or_create(
                    tenant=tenant,
                    user=student_user,
                    course=course_obj,
                    defaults={"status": Enrollment.Status.ACTIVE},
                )

                if enr.status != Enrollment.Status.ACTIVE:
                    enr.status = Enrollment.Status.ACTIVE

                    enr.save()

                inv_no = f"INV-MANUAL-{uuid.uuid4().hex[:6].upper()}"

                StudentInvoice.objects.get_or_create(
                    tenant=tenant,
                    student=student_user,
                    item_title=f"Manual Enrollment: {course_obj.title}",
                    defaults={
                        "invoice_no": inv_no,
                        "amount": course_obj.price if not course_obj.is_free else 0,
                        "payment_method": "Admin Manual Entry",
                        "transaction_id": f"MANUAL-{uuid.uuid4().hex[:6].upper()}",
                        "status": "PAID",
                    },
                )

                messages.success(
                    request,
                    f"🎉 শিক্ষার্থী '{student_user.get_full_name() or student_user.email}' কে '{course_obj.title}' কোর্সে সফলভাবে ম্যানুয়ালি ভর্তি করা হয়েছে!",
                )

            else:
                messages.error(request, "কোর্স বা শিক্ষার্থী নির্বাচনে ত্রুটি হয়েছে।")

            return redirect(f"{request.path}?tab=students")

        # 12. In-Dashboard Toggle Student Active Status

        elif action == "toggle_student_status":
            student_id = request.POST.get("student_id")

            mem = (
                TenantMembership.objects.unscoped()
                .filter(
                    tenant=tenant,
                    user_id=student_id,
                    role=TenantMembership.Role.STUDENT,
                )
                .first()
            )

            if mem:
                mem.is_active = not mem.is_active

                mem.save(update_fields=["is_active"])

                state_bn = "সক্রিয় (Active)" if mem.is_active else "নিষ্ক্রিয় (Inactive)"

                messages.success(
                    request, f"শিক্ষার্থীর অ্যাকাউন্ট স্ট্যাটাস '{state_bn}' করা হয়েছে।"
                )

            return redirect(f"{request.path}?tab=students")

        # 13. Create Coupon
        elif action == "create_coupon":
            code = request.POST.get("code", "").strip().upper()
            discount_percent = int(request.POST.get("discount_percent", 10) or 10)
            max_uses = int(request.POST.get("max_uses", 100) or 100)
            valid_until = request.POST.get("valid_until") or None
            if code:
                if Coupon.objects.filter(tenant=tenant, code=code).exists():
                    messages.error(request, f"কুপন কোড '{code}' আগে থেকেই আছে।")
                else:
                    Coupon.objects.create(
                        tenant=tenant,
                        code=code,
                        discount_percent=min(max(discount_percent, 1), 100),
                        max_uses=max(max_uses, 1),
                        valid_until=valid_until,
                    )
                    messages.success(request, f"নতুন কুপন '{code}' ({discount_percent}% ছাড়) তৈরি হয়েছে!")
            return redirect(f"{request.path}?tab=coupons")

        elif action == "toggle_coupon":
            coupon_id = request.POST.get("coupon_id")
            coupon = Coupon.objects.filter(tenant=tenant, id=coupon_id).first()
            if coupon:
                coupon.is_active = not coupon.is_active
                coupon.save(update_fields=["is_active"])
                messages.success(request, f"কুপন '{coupon.code}' স্ট্যাটাস আপডেট হয়েছে।")
            return redirect(f"{request.path}?tab=coupons")

        elif action == "delete_coupon":
            coupon_id = request.POST.get("coupon_id")
            Coupon.objects.filter(tenant=tenant, id=coupon_id).delete()
            messages.success(request, "কুপনটি ডিলিট করা হয়েছে।")
            return redirect(f"{request.path}?tab=coupons")

        # 14. Staff & Role Management (RBAC)
        elif action == "add_staff_member":
            identifier = request.POST.get("identifier", "").strip()
            role = request.POST.get("role", TenantMembership.Role.INSTRUCTOR)
            full_name = request.POST.get("full_name", "").strip()
            password = request.POST.get("password", "").strip()
            allowed_roles = [
                TenantMembership.Role.ADMIN,
                TenantMembership.Role.INSTRUCTOR,
                TenantMembership.Role.ACCOUNTANT,
                TenantMembership.Role.MODERATOR,
            ]
            if identifier and role in allowed_roles:
                User = get_user_model()
                staff_user = User.objects.filter(email__iexact=identifier).first()
                if not staff_user and identifier.isdigit():
                    staff_user = User.objects.filter(email__startswith=f"{identifier}@").first()
                if not staff_user:
                    email_val = identifier if "@" in identifier else f"{identifier}@staff.academy"
                    staff_user = User.objects.create_user(
                        username=email_val,
                        email=email_val,
                        password=password or "Staff@1234",
                        first_name=full_name or identifier,
                    )
                mem, created = TenantMembership.objects.unscoped().get_or_create(
                    tenant=tenant,
                    user=staff_user,
                    defaults={"role": role, "is_active": True},
                )
                if not created:
                    mem.role = role
                    mem.is_active = True
                    mem.save(update_fields=["role", "is_active"])
                messages.success(request, f"টিম মেম্বার '{staff_user.get_full_name() or staff_user.email}' কে '{role}' রোলে যুক্ত করা হয়েছে।")
            return redirect(f"{request.path}?tab=staff")

        elif action == "create_batch":
            b_name = request.POST.get("name", "").strip()
            b_session = request.POST.get("session", "").strip()
            b_active = request.POST.get("is_active") in ["on", "true", "1"]
            if b_name:
                b = AcademyBatch.objects.create(
                    tenant=tenant,
                    name=b_name,
                    session=b_session,
                    is_active=b_active,
                )
                messages.success(request, f"ব্যাচ '{b.name}' (#{b.batch_serial}) তৈরি হয়েছে!")
            return redirect(f"{request.path}?tab=batches")

        elif action == "update_batch":
            batch_id = request.POST.get("batch_id")
            b = get_object_or_404(AcademyBatch, id=batch_id, tenant=tenant)
            b.name = request.POST.get("name", b.name).strip() or b.name
            b.session = request.POST.get("session", b.session).strip()
            b.is_active = request.POST.get("is_active") in ["on", "true", "1"]
            b.save()
            messages.success(request, f"ব্যাচ '{b.name}' আপডেট করা হয়েছে!")
            return redirect(f"{request.path}?tab=batches")

        elif action == "delete_batch":
            batch_id = request.POST.get("batch_id")
            b = get_object_or_404(AcademyBatch, id=batch_id, tenant=tenant)
            b_name = b.name
            b.delete()
            messages.success(request, f"ব্যাচ '{b_name}' মুছে ফেলা হয়েছে!")
            return redirect(f"{request.path}?tab=batches")

        elif action == "admin_reply_support":
            thread_id = request.POST.get("thread_id")
            reply_msg = request.POST.get("reply_message", "").strip()
            is_ajax = (
                request.headers.get("X-Requested-With") == "XMLHttpRequest"
                or request.POST.get("ajax") == "1"
            )
            thread_obj = SupportThread.objects.filter(tenant=tenant, id=thread_id).first()
            if thread_obj and reply_msg:
                msg_obj = SupportChatMessage.objects.create(
                    tenant=tenant,
                    thread=thread_obj,
                    sender=request.user,
                    message=reply_msg,
                    is_staff_reply=True,
                )
                thread_obj.status = SupportThread.Status.IN_PROGRESS
                thread_obj.save(update_fields=["status", "updated_at"])
                if is_ajax:
                    return JsonResponse(
                        {
                            "ok": True,
                            "status": thread_obj.get_status_display(),
                            "message": {
                                "id": msg_obj.id,
                                "message": msg_obj.message,
                                "is_staff_reply": True,
                                "created_at": timezone.localtime(msg_obj.created_at).strftime("%d %b, %I:%M %p"),
                            },
                        }
                    )
                messages.success(request, "শিক্ষার্থীর প্রশ্নের উত্তর পাঠানো হয়েছে!")
            elif is_ajax:
                return JsonResponse({"ok": False, "error": "বার্তা লিখুন।"}, status=400)
            return redirect(f"{request.path}?tab=support_chat")

        elif action == "update_staff_role":
            membership_id = request.POST.get("membership_id")
            new_role = request.POST.get("role")
            mem = TenantMembership.objects.unscoped().filter(tenant=tenant, id=membership_id).first()
            if mem and new_role in [
                TenantMembership.Role.ADMIN,
                TenantMembership.Role.INSTRUCTOR,
                TenantMembership.Role.ACCOUNTANT,
                TenantMembership.Role.MODERATOR,
                TenantMembership.Role.STUDENT,
            ]:
                mem.role = new_role
                mem.save(update_fields=["role"])
                messages.success(request, "টিম মেম্বারের রোল আপডেট করা হয়েছে।")
            return redirect(f"{request.path}?tab=staff")

        elif action == "save_chatbot_profile":
            profile, _ = ChatbotProfile.objects.get_or_create(tenant=tenant)
            profile.is_active = request.POST.get("is_active") in ["on", "true", "1"]
            profile.established_info = request.POST.get("established_info", "").strip()
            profile.teaching_style = request.POST.get("teaching_style", "").strip()
            profile.courses_and_fees = request.POST.get("courses_and_fees", "").strip()
            profile.results_and_reviews = request.POST.get("results_and_reviews", "").strip()
            profile.support_phone = request.POST.get("support_phone", "").strip()
            profile.office_address = request.POST.get("office_address", "").strip()
            profile.save()
            messages.success(request, "চ্যাটবট প্রোফাইল ও তথ্য সফলভাবে সংরক্ষণ করা হয়েছে!")
            return redirect(f"{request.path}?tab=chatbot_setup")

        elif action == "create_chatbot_faq":
            q_text = request.POST.get("question", "").strip()
            a_text = request.POST.get("answer", "").strip()
            if q_text and a_text:
                ChatbotFAQ.objects.create(
                    tenant=tenant,
                    question=q_text,
                    answer=a_text,
                    is_active=request.POST.get("is_active", "on") in ["on", "true", "1"],
                )
                messages.success(request, "নতুন প্রশ্ন ও উত্তর যুক্ত করা হয়েছে!")
            else:
                messages.error(request, "প্রশ্ন এবং উত্তর উভয়ই লিখুন।")
            return redirect(f"{request.path}?tab=chatbot_setup")

        elif action == "update_chatbot_faq":
            faq_id = (request.POST.get("faq_id") or "").strip()
            if not faq_id.isdigit():
                messages.error(request, "অবৈধ প্রশ্ন আইডি।")
                return redirect(f"{request.path}?tab=chatbot_setup")
            faq = get_object_or_404(ChatbotFAQ, id=int(faq_id), tenant=tenant)
            q_text = request.POST.get("question", "").strip()
            a_text = request.POST.get("answer", "").strip()
            if q_text and a_text:
                faq.question = q_text
                faq.answer = a_text
                faq.is_active = request.POST.get("is_active") in ["on", "true", "1"]
                faq.save()
                messages.success(request, "প্রশ্ন ও উত্তর আপডেট করা হয়েছে!")
            return redirect(f"{request.path}?tab=chatbot_setup")

        elif action == "delete_chatbot_faq":
            faq_id = (request.POST.get("faq_id") or "").strip()
            if not faq_id.isdigit():
                return redirect(f"{request.path}?tab=chatbot_setup")
            faq = get_object_or_404(ChatbotFAQ, id=int(faq_id), tenant=tenant)
            faq.delete()
            messages.success(request, "প্রশ্ন ও উত্তর মুছে ফেলা হয়েছে।")
            return redirect(f"{request.path}?tab=chatbot_setup")

        elif action == "delete_chatbot_lead":
            lead_id = (request.POST.get("lead_id") or "").strip()
            if not lead_id.isdigit():
                return redirect(f"{request.path}?tab=chatbot_setup")
            lead = get_object_or_404(ChatbotLead, id=int(lead_id), tenant=tenant)
            lead.delete()
            messages.success(request, "লিড রেকর্ড মুছে ফেলা হয়েছে।")
            return redirect(f"{request.path}?tab=chatbot_setup")

    active_admin_session = _get_active_admin_session(request, tenant)

    courses = _filter_qs_by_session(
        Course.objects.all().prefetch_related("modules", "enrollments"),
        active_admin_session,
        has_batch=True,
        date_field="created_at",
    )

    total_modules = sum(c.modules.count() for c in courses)

    # 1. Fetch all TenantMemberships for students

    student_memberships = _filter_qs_by_session(
        TenantMembership.objects.unscoped()
        .filter(tenant=tenant, role=TenantMembership.Role.STUDENT)
        .select_related("user", "batch")
        .order_by("-joined_at"),
        active_admin_session,
        has_batch=True,
        date_field="joined_at",
    )

    membership_user_ids = set(student_memberships.values_list("user_id", flat=True))

    # 2. Also check if there are users with enrollments, invoices or exam attempts for this tenant

    enrollment_user_ids = set(
        Enrollment.objects.filter(tenant=tenant).values_list("user_id", flat=True)
    )

    invoice_user_ids = set(
        StudentInvoice.objects.filter(tenant=tenant).values_list(
            "student_id", flat=True
        )
    )

    attempt_user_ids = set(
        ExamAttempt.objects.filter(tenant=tenant).values_list("student_id", flat=True)
    )

    all_student_user_ids = (
        membership_user_ids | enrollment_user_ids | invoice_user_ids | attempt_user_ids
    )

    # Auto-ensure TenantMembership for any student users who enrolled

    for u_id in all_student_user_ids - membership_user_ids:
        TenantMembership.objects.unscoped().get_or_create(
            tenant=tenant,
            user_id=u_id,
            defaults={"role": TenantMembership.Role.STUDENT, "is_active": True},
        )

    # Re-fetch memberships to have the complete, unified student list

    student_memberships = _filter_qs_by_session(
        TenantMembership.objects.unscoped()
        .filter(tenant=tenant, role=TenantMembership.Role.STUDENT)
        .select_related("user", "batch")
        .order_by("-joined_at"),
        active_admin_session,
        has_batch=True,
        date_field="joined_at",
    )

    # Pre-fetch enrollments, exams, and invoices by student

    tenant_enrollments = _filter_qs_by_session(
        Enrollment.objects.filter(tenant=tenant)
        .select_related("user", "course")
        .order_by("-enrolled_at"),
        active_admin_session,
        has_batch=False,
        date_field="enrolled_at",
        course_batch_relation="course__batch",
    )

    # Map user_id to enrollments list

    user_enrollments_map = {}

    for enr in tenant_enrollments:
        user_enrollments_map.setdefault(enr.user_id, []).append(enr)

    # Map user_id to exams count

    exam_attempts_count_map = {}

    for att in ExamAttempt.objects.filter(tenant=tenant).values("student_id"):
        sid = att["student_id"]

        exam_attempts_count_map[sid] = exam_attempts_count_map.get(sid, 0) + 1

    # Map user_id to total paid invoices

    from decimal import Decimal

    invoices_paid_map = {}

    for inv in StudentInvoice.objects.filter(tenant=tenant, status="PAID").values(
        "student_id", "amount"
    ):
        sid = inv["student_id"]

        invoices_paid_map[sid] = invoices_paid_map.get(sid, Decimal(0)) + inv["amount"]

    # Compile comprehensive registered_students list

    registered_students_data = []

    for mem in student_memberships:
        u = mem.user

        enrs = user_enrollments_map.get(u.id, [])

        exams_cnt = exam_attempts_count_map.get(u.id, 0)

        total_paid = invoices_paid_map.get(u.id, Decimal(0))

        phone = ""

        if "@student.academy" in u.email:
            phone = u.email.split("@")[0]

        registered_students_data.append(
            {
                "membership_id": mem.id,
                "student_serial": mem.student_serial or mem.id,
                "batch_id": mem.batch_id,
                "batch_label": f"{mem.batch.name} ({mem.batch.session})" if (mem.batch and mem.batch.session) else (mem.batch.name if mem.batch else ""),
                "user_id": u.id,
                "user": u,
                "name": u.get_full_name() or u.email,
                "email": u.email,
                "phone": phone,
                "joined_at": mem.joined_at or u.date_joined,
                "is_active": mem.is_active,
                "enrollments": enrs,
                "enrolled_courses_count": len(enrs),
                "exams_count": exams_cnt,
                "total_paid": total_paid,
            }
        )

    total_registered_students = len(registered_students_data)

    total_enrollments = tenant_enrollments.count()

    unique_students_count = total_registered_students

    total_exams_attempted = ExamAttempt.objects.filter(tenant=tenant).count()

    total_student_payments = sum(
        inv["amount"]
        for inv in StudentInvoice.objects.filter(tenant=tenant, status="PAID").values(
            "amount"
        )
    )

    # Financial Ledger & Accounts Metrics

    transactions = _filter_qs_by_session(
        FinancialLedger.objects.filter(tenant=tenant).order_by(
            "-transaction_date", "-id"
        ),
        active_admin_session,
        has_batch=False,
        date_field="transaction_date",
    )

    total_income = sum(
        t.amount
        for t in transactions
        if t.transaction_type == FinancialLedger.TransactionType.INCOME
    )

    total_expense = sum(
        t.amount
        for t in transactions
        if t.transaction_type == FinancialLedger.TransactionType.EXPENSE
    )

    net_balance = total_income - total_expense

    # Live Online Class Sessions

    live_sessions = (
        LiveClassSession.objects.filter(tenant=tenant)
        .select_related("course")
        .order_by("-scheduled_at")
    )

    published_count = sum(1 for c in courses if c.status == Course.Status.PUBLISHED)

    draft_count = len(courses) - published_count

    subscription = getattr(tenant, "subscription", None) if tenant else None

    max_courses = (
        subscription.plan.max_courses if (subscription and subscription.plan) else 5
    )

    course_usage_percent = int((len(courses) / max_courses) * 100) if max_courses else 0

    plans = SubscriptionPlan.objects.all().order_by("price_monthly")

    is_subscription_expired = tenant.is_subscription_expired if tenant else False

    if tenant:
        tenant.generate_domain_token()

    coupons = Coupon.objects.filter(tenant=tenant).order_by("-created_at")
    leads_data = [s for s in registered_students_data if s["enrolled_courses_count"] == 0]
    staff_members = (
        TenantMembership.objects.unscoped()
        .filter(
            tenant=tenant,
            role__in=[
                TenantMembership.Role.ADMIN,
                TenantMembership.Role.INSTRUCTOR,
                TenantMembership.Role.ACCOUNTANT,
                TenantMembership.Role.MODERATOR,
            ],
        )
        .select_related("user")
        .order_by("role", "-joined_at")
    )
    staff_roles = [
        (TenantMembership.Role.INSTRUCTOR, "Instructor (শিক্ষক)"),
        (TenantMembership.Role.ACCOUNTANT, "Accountant (হিসাবরক্ষক)"),
        (TenantMembership.Role.MODERATOR, "Moderator (মডারেটর)"),
        (TenantMembership.Role.ADMIN, "Admin / Owner (অ্যাডমিন)"),
    ]

    batches_qs = AcademyBatch.objects.filter(tenant=tenant).order_by("-created_at")
    if active_admin_session:
        batches_qs = batches_qs.filter(session=active_admin_session)
    batches = batches_qs
    selected_batch_id = request.GET.get("batch", "").strip()

    support_threads_admin = (
        SupportThread.objects.filter(tenant=tenant)
        .select_related("student")
        .prefetch_related("messages__sender")
        .order_by("-updated_at")[:50]
    )

    chatbot_profile, _ = ChatbotProfile.objects.get_or_create(tenant=tenant)
    chatbot_faqs = ChatbotFAQ.objects.filter(tenant=tenant).order_by("-id")
    chatbot_leads = ChatbotLead.objects.filter(tenant=tenant).order_by("-created_at")[:100]

    return render(
        request,
        "courses/backend/dashboard.html",
        {
            "courses": courses,
            "batches": batches,
            "selected_batch_id": selected_batch_id,
            "support_threads_admin": support_threads_admin,
            "chatbot_profile": chatbot_profile,
            "chatbot_faqs": chatbot_faqs,
            "chatbot_leads": chatbot_leads,
            "enrollments": tenant_enrollments,
            "registered_students": registered_students_data,
            "leads": leads_data,
            "coupons": coupons,
            "staff_members": staff_members,
            "staff_roles": staff_roles,
            "total_registered_students": total_registered_students,
            "total_enrollments": total_enrollments,
            "unique_students_count": unique_students_count,
            "total_exams_attempted": total_exams_attempted,
            "total_student_payments": total_student_payments,
            "transactions": transactions,
            "total_income": total_income,
            "total_expense": total_expense,
            "net_balance": net_balance,
            "live_sessions": live_sessions,
            "total_modules": total_modules,
            "published_count": published_count,
            "draft_count": draft_count,
            "subscription": subscription,
            "plans": plans,
            "is_subscription_expired": is_subscription_expired,
            "max_courses": max_courses,
            "course_usage_percent": course_usage_percent,
            "tenant": tenant,
            "branding": tenant.branding if tenant else {},
        },
    )


@login_required
def student_learning_dashboard(request, tab=None):
    """



    Comprehensive, Multi-Feature Student Dashboard & Learner Portal.



    Includes:



    1. [নিউজ ফিড] (Community News Feed & Student Blog Posts with likes & comments)



    2. [আমার কোর্সসমূহ] (Enrolled Courses with curriculum progress & resume player)



    3. [ক্লাস রুটিন] (Weekly Class Timetable with live class links)



    4. [ফলাফল] (Exam Results, Marksheets & Report Cards)



    5. [সাপোর্ট] (Live Messenger-Style Direct Chat Support)



    6. [প্রোফাইল] (Student Profile, Institution, Batch & Settings)



    7. [ইনভয়েস] (Official Billing Invoices & Receipts)



    8. [আমার অর্ডার] (Physical Book Store Order Tracking)



    9. [ক্লাব] (Study Clubs & Groups with discussions, likes & comments)



    10. ব্রাউজ ([সকল কোর্স] ও [সকল বই])



    """

    tenant = getattr(request, "tenant", None)

    active_tab = (
        tab or request.GET.get("tab") or request.POST.get("active_tab") or "overview"
    )

    # -------------------------------------------------------------

    # POST ACTION HANDLERS

    # -------------------------------------------------------------

    if request.method == "POST":
        action = request.POST.get("action")

        # 1. Feed: Create Post

        if action == "create_feed_post":
            content = request.POST.get("content", "").strip()

            title = request.POST.get("title", "").strip()

            category = request.POST.get("category", FeedPost.Category.GENERAL)

            if content:
                FeedPost.objects.create(
                    tenant=tenant,
                    author=request.user,
                    title=title,
                    content=content,
                    category=category,
                )

                messages.success(
                    request, "আপনার পোস্টটি সফলভাবে কমিউনিটি ফিডে প্রকাশিত হয়েছে!"
                )

            return redirect(f"{request.path}?tab=newsfeed")

        # 2. Feed: Like Post

        elif action == "like_feed_post":
            post_id = request.POST.get("post_id")

            post = FeedPost.objects.filter(id=post_id).first()

            if post:
                like, created = FeedLike.objects.get_or_create(
                    tenant=tenant, post=post, user=request.user
                )

                if not created:
                    like.delete()

            return redirect(f"{request.path}?tab=newsfeed#post-{post_id}")

        # 3. Feed: Comment on Post

        elif action == "comment_feed_post":
            post_id = request.POST.get("post_id")

            comment_text = (
                request.POST.get("comment_text", "").strip()
                or request.POST.get("content", "").strip()
            )

            post = FeedPost.objects.filter(id=post_id).first()

            if post and comment_text:
                FeedComment.objects.create(
                    tenant=tenant,
                    post=post,
                    author=request.user,
                    content=comment_text,
                )

                messages.success(request, "মন্তব্য যুক্ত হয়েছে!")

            return redirect(f"{request.path}?tab=newsfeed#post-{post_id}")

        # 4. Support: Create New Thread / Send Message

        elif action == "create_support_thread":
            subject = request.POST.get("subject", "").strip()

            category = request.POST.get("category", "কোর্স ও ক্লাস সংক্রান্ত")

            initial_message = request.POST.get("message", "").strip()

            if subject and initial_message:
                thread = SupportThread.objects.create(
                    tenant=tenant,
                    student=request.user,
                    subject=subject,
                    category=category,
                    status=SupportThread.Status.OPEN,
                )

                SupportChatMessage.objects.create(
                    tenant=tenant,
                    thread=thread,
                    sender=request.user,
                    message=initial_message,
                    is_staff_reply=False,
                )

                messages.success(
                    request, "সাপোর্ট মেসেজ পাঠানো হয়েছে! মেন্টর টিম দ্রুত উত্তর দেবে।"
                )

                return redirect(f"{request.path}?tab=support&thread_id={thread.id}")

            return redirect(f"{request.path}?tab=support")

        elif action == "send_support_message":
            thread_id = request.POST.get("thread_id")

            message_text = request.POST.get("message", "").strip()

            thread = SupportThread.objects.filter(
                id=thread_id, student=request.user
            ).first()

            if thread and message_text:
                SupportChatMessage.objects.create(
                    tenant=tenant,
                    thread=thread,
                    sender=request.user,
                    message=message_text,
                    is_staff_reply=False,
                )

                thread.updated_at = timezone.now()

                thread.save(update_fields=["updated_at"])

                return redirect(f"{request.path}?tab=support&thread_id={thread.id}")

            return redirect(f"{request.path}?tab=support")

        # 5. Profile: Update Profile Information

        elif action == "update_profile":
            first_name = request.POST.get("first_name", "").strip()

            last_name = request.POST.get("last_name", "").strip()

            phone = request.POST.get("phone", "").strip()

            user = request.user

            if first_name:
                user.first_name = first_name

            if last_name:
                user.last_name = last_name

            user.save()

            messages.success(request, "প্রোফাইল তথ্য সফলভাবে আপডেট হয়েছে!")

            return redirect(f"{request.path}?tab=profile")

        # 6. Clubs: Join Club

        elif action == "join_club":
            club_id = request.POST.get("club_id")

            club = StudentClub.objects.filter(id=club_id).first()

            if club:
                ClubMembership.objects.get_or_create(
                    tenant=tenant, club=club, user=request.user
                )

                messages.success(request, f"আপনি '{club.title}' ক্লাবে যুক্ত হয়েছেন!")

                return redirect(f"{request.path}?tab=clubs&club_slug={club.slug}")

            return redirect(f"{request.path}?tab=clubs")

        # 7. Clubs: Create Post in Club

        elif action == "create_club_post":
            club_id = request.POST.get("club_id")

            title = request.POST.get("title", "").strip()

            content = request.POST.get("content", "").strip()

            club = StudentClub.objects.filter(id=club_id).first()

            if club and content:
                ClubPost.objects.create(
                    tenant=tenant,
                    club=club,
                    author=request.user,
                    title=title,
                    content=content,
                )

                messages.success(request, "ক্লাব গ্রুপে আপনার পোস্ট প্রকাশিত হয়েছে!")

                return redirect(f"{request.path}?tab=clubs&club_slug={club.slug}")

            return redirect(f"{request.path}?tab=clubs")

        # 8. Clubs: Like Post

        elif action == "like_club_post":
            club_post_id = request.POST.get("club_post_id")

            club_post = ClubPost.objects.filter(id=club_post_id).first()

            if club_post:
                like, created = ClubLike.objects.get_or_create(
                    tenant=tenant, post=club_post, user=request.user
                )

                if not created:
                    like.delete()

                return redirect(
                    f"{request.path}?tab=clubs&club_slug={club_post.club.slug}#post-{club_post.id}"
                )

            return redirect(f"{request.path}?tab=clubs")

        # 9. Clubs: Comment on Club Post

        elif action == "comment_club_post":
            club_post_id = request.POST.get("club_post_id")

            comment_text = request.POST.get("comment_text", "").strip()

            club_post = ClubPost.objects.filter(id=club_post_id).first()

            if club_post and comment_text:
                ClubComment.objects.create(
                    tenant=tenant,
                    post=club_post,
                    author=request.user,
                    content=comment_text,
                )

                messages.success(request, "মন্তব্য সফলভাবে যোগ করা হয়েছে!")

                return redirect(
                    f"{request.path}?tab=clubs&club_slug={club_post.club.slug}#post-{club_post.id}"
                )

            return redirect(f"{request.path}?tab=clubs")

        # 10. Direct 1-Click Enroll Course

        elif action == "enroll_course":
            course_id = request.POST.get("course_id")

            course = Course.objects.filter(
                id=course_id, status=Course.Status.PUBLISHED
            ).first()

            if course:
                enrollment, created = Enrollment.objects.get_or_create(
                    tenant=tenant,
                    user=request.user,
                    course=course,
                    defaults={"status": Enrollment.Status.ACTIVE},
                )

                import secrets

                inv_no = f"INV-{timezone.now().year}-{secrets.token_hex(4).upper()}"

                StudentInvoice.objects.get_or_create(
                    tenant=tenant,
                    student=request.user,
                    item_title=course.title,
                    defaults={
                        "invoice_no": inv_no,
                        "amount": course.price,
                        "payment_method": "bKash Online Gateway",
                        "transaction_id": f"TRX{secrets.token_hex(5).upper()}",
                        "status": "PAID",
                    },
                )

                messages.success(
                    request,
                    f"অভিনন্দন! আপনি '{course.title}' কোর্সে সফলভাবে এনরোল করেছেন।",
                )

                return redirect(f"{request.path}?tab=my_courses")

        # 11. Direct 1-Click Order Book

        elif action == "order_book":
            book_id = request.POST.get("book_id")

            address = (
                request.POST.get("address", "").strip()
                or request.POST.get("shipping_address", "").strip()
            )

            phone = (
                request.POST.get("phone", "").strip()
                or request.POST.get("phone_number", "").strip()
            )

            quantity = int(request.POST.get("quantity", 1) or 1)

            book = Book.objects.filter(id=book_id).first()

            if book and address and phone:
                price = book.discount_price if book.discount_price else book.price

                total_amt = price * quantity

                order = BookOrder.objects.create(
                    tenant=tenant,
                    student=request.user,
                    book=book,
                    quantity=quantity,
                    total_amount=total_amt,
                    shipping_address=address,
                    phone_number=phone,
                    status=BookOrder.Status.PROCESSING,
                )

                import secrets

                inv_no = (
                    f"INV-BOOK-{timezone.now().year}-{secrets.token_hex(4).upper()}"
                )

                StudentInvoice.objects.create(
                    tenant=tenant,
                    student=request.user,
                    invoice_no=inv_no,
                    item_title=f"বই অর্ডার: {book.title} (Qty: {quantity})",
                    amount=total_amt,
                    payment_method="Cash on Delivery (COD)",
                    transaction_id=f"COD{secrets.token_hex(4).upper()}",
                    status="PAID",
                )

                messages.success(
                    request,
                    f"আপনার '{book.title}' বইয়ের অর্ডারটি সফলভাবে গ্রহণ করা হয়েছে! ট্র্যাকিং নিচে দেখতে পারেন।",
                )

                return redirect(f"{request.path}?tab=orders")

    # -------------------------------------------------------------

    # DATA AGGREGATION FOR ALL 10 TABS

    # -------------------------------------------------------------

    # Tab 1: Community News Feed

    feed_category = request.GET.get("feed_cat")

    feed_posts = (
        FeedPost.objects.all()
        .select_related("author")
        .prefetch_related("likes", "comments__author")
        .order_by("-created_at")
    )

    if feed_category:
        feed_posts = feed_posts.filter(category=feed_category)

    user_liked_feed_ids = set(
        FeedLike.objects.filter(user=request.user).values_list("post_id", flat=True)
    )

    # Tab 2: My Courses

    enrollments = Enrollment.objects.filter(
        user=request.user,
        status=Enrollment.Status.ACTIVE,
    ).select_related("course")

    enrolled_courses_data = []

    enrolled_course_ids = []

    for enrollment in enrollments:
        course = enrollment.course

        enrolled_course_ids.append(course.id)

        progress = course.get_user_progress(request.user)

        lessons = list(
            Lesson.objects.filter(module__course=course)
            .select_related("module")
            .order_by("module__order", "order")
        )

        resume_lesson = None

        for l in lessons:
            if l.id not in progress["completed_ids"]:
                resume_lesson = l

                break

        if not resume_lesson and lessons:
            resume_lesson = lessons[0]

        enrolled_courses_data.append(
            {
                "course": course,
                "progress": progress,
                "resume_lesson": resume_lesson,
                "is_completed": progress["percent"] == 100
                and progress["total_lessons"] > 0,
                "enrolled_at": enrollment.enrolled_at,
            }
        )

    total_enrolled = len(enrolled_courses_data)

    completed_courses_count = sum(
        1 for item in enrolled_courses_data if item["is_completed"]
    )

    total_lessons_completed = sum(
        item["progress"]["completed_count"] for item in enrolled_courses_data
    )

    # Tab 3: Class Routine

    routines = (
        ClassRoutine.objects.filter(is_active=True)
        .select_related("course")
        .order_by("day", "start_time")
    )

    # Tab 4: Exam & Academic Results

    results = StudentResult.objects.filter(student=request.user).order_by(
        "-published_date", "-id"
    )

    # Tab 5: Live Support Threads & Messages

    support_threads = (
        SupportThread.objects.filter(student=request.user)
        .prefetch_related("messages__sender")
        .order_by("-updated_at")
    )

    selected_thread_id = request.GET.get("thread_id")

    selected_thread = None

    if selected_thread_id:
        selected_thread = support_threads.filter(id=selected_thread_id).first()

    if not selected_thread:
        selected_thread = support_threads.first()

    # Tab 6: Invoices & Receipts

    invoices = StudentInvoice.objects.filter(student=request.user).order_by("-paid_at")

    # Tab 7: Book Orders

    orders = (
        BookOrder.objects.filter(student=request.user)
        .select_related("book")
        .order_by("-created_at")
    )

    # Tab 8: Study Clubs

    clubs = StudentClub.objects.filter(is_active=True).prefetch_related(
        "memberships", "posts__author", "posts__likes", "posts__comments__author"
    )

    user_joined_club_ids = set(
        ClubMembership.objects.filter(user=request.user).values_list(
            "club_id", flat=True
        )
    )

    user_liked_club_post_ids = set(
        ClubLike.objects.filter(user=request.user).values_list("post_id", flat=True)
    )

    selected_club_slug = request.GET.get("club_slug")

    selected_club = None

    if selected_club_slug:
        selected_club = clubs.filter(slug=selected_club_slug).first()

    if not selected_club:
        selected_club = clubs.first()

    # Tab 9 & 10: Browse Courses & Books

    available_courses = Course.objects.filter(
        status=Course.Status.PUBLISHED
    ).select_related("instructor")

    available_books = Book.objects.filter(in_stock=True).order_by(
        "-is_featured", "-created_at"
    )

    # Enrolled Exam Groups for this student
    enrolled_exam_groups_qs = (
        ExamGroup.objects.filter(
            enrollments__user=request.user, enrollments__is_paid=True, is_published=True
        )
        .distinct()
        .prefetch_related("exams__questions", "subgroups__exams__questions")
    )

    # Available standalone / free exams & exams belonging to enrolled groups
    enrolled_group_ids = list(enrolled_exam_groups_qs.values_list("id", flat=True))
    available_exams = (
        Exam.objects.filter(is_published=True, show_on_student_dashboard=True)
        .prefetch_related("questions", "attempts", "groups")
        .order_by("-created_at")
    )

    # Exam Attempts & Stats for Student Dashboard Overview

    exam_attempts_qs = ExamAttempt.objects.filter(student=request.user)

    total_exams_taken = exam_attempts_qs.count()

    passed_exams_count = exam_attempts_qs.filter(is_passed=True).count()

    recent_exam_attempts = exam_attempts_qs.select_related("exam").order_by(
        "-submitted_at"
    )[:6]

    if total_exams_taken > 0:
        scores = [a.percentage for a in exam_attempts_qs]

        avg_exam_score = round(sum(scores) / len(scores), 1)

    else:
        avg_exam_score = 0.0

    in_progress_courses_count = max(0, total_enrolled - completed_courses_count)

    if total_enrolled > 0:
        overall_progress = round(
            sum(item["progress"]["percent"] for item in enrolled_courses_data)
            / total_enrolled
        )

    else:
        overall_progress = 0

    # -------------------------------------------------------------
    # CHORCHA-STYLE DASHBOARD EXTENDED DATA
    # -------------------------------------------------------------
    today_exams_data = []
    for exam in available_exams[:10]:
        attempts = list(exam.attempts.all())
        top_score = max([a.score for a in attempts], default=None) if attempts else None
        top_mark_str = (
            str(top_score).rstrip("0").rstrip(".") if top_score is not None else None
        )

        group = exam.groups.filter(is_published=True).first()
        batch_title = group.title if group else "HSC26 Medical Exam Batch"

        q_count = exam.questions.count()
        duration_minutes = exam.duration_minutes or 30
        if duration_minutes >= 60:
            duration_str = (
                f"{duration_minutes // 60} ঘণ্টা"
                if duration_minutes % 60 == 0
                else f"{duration_minutes} মিনিট"
            )
        else:
            duration_str = f"{duration_minutes} মিনিট"

        group_slugs = list(exam.groups.values_list("slug", flat=True))
        user_attempt = None
        if request.user.is_authenticated:
            user_attempt = (
                ExamAttempt.objects.filter(exam=exam, student=request.user)
                .order_by("-id")
                .first()
            )
        has_attempted = bool(user_attempt)
        result_url = (
            reverse(
                "courses:exam_result",
                kwargs={"exam_slug": exam.slug, "attempt_id": user_attempt.id},
            )
            if user_attempt
            else exam.get_absolute_url()
        )

        # classify into recent, upcoming, past based on id or order
        idx = len(today_exams_data)
        ftype = "recent" if idx % 3 == 0 else ("upcoming" if idx % 3 == 1 else "past")

        if ftype == "recent":
            badge_text = "Weekly"
            badge_class = "bg-indigo-100 dark:bg-indigo-950/60 text-indigo-700 dark:text-indigo-300"
            status_badge = "লাইভ আছে"
            status_badge_class = "bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300"
        elif ftype == "upcoming":
            badge_text = "Upcoming"
            badge_class = (
                "bg-amber-100 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300"
            )
            status_badge = "আসন্ন পরীক্ষা"
            status_badge_class = (
                "bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300"
            )
        else:
            badge_text = "Archived"
            badge_class = (
                "bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300"
            )
            status_badge = "আগের পরীক্ষা"
            status_badge_class = (
                "bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300"
            )

        today_exams_data.append(
            {
                "exam": exam,
                "id": exam.id,
                "title": exam.title,
                "slug": exam.slug,
                "batch_title": batch_title,
                "group_slugs": group_slugs,
                "filter_type": ftype,
                "badge_text": badge_text,
                "badge_class": badge_class,
                "status_badge": status_badge,
                "status_badge_class": status_badge_class,
                "duration_str": duration_str,
                "questions_count": q_count,
                "total_marks": int(exam.total_marks or (q_count * 1)),
                "top_mark": top_mark_str or "৯৮.৭৫",
                "participants_count": len(attempts) if len(attempts) > 0 else 77,
                "is_live": (ftype == "recent"),
                "status_text": (
                    f"সম্পন্ন (প্রাপ্ত মার্কস: {user_attempt.score})"
                    if has_attempted
                    else (
                        "লাইভ আছে - ১ দিন বাকি"
                        if ftype == "recent"
                        else ("আসন্ন পরীক্ষা" if ftype == "upcoming" else "পরীক্ষা সমাপ্ত")
                    )
                ),
                "get_absolute_url": exam.get_absolute_url(),
                "has_attempted": has_attempted,
                "user_attempt_id": user_attempt.id if user_attempt else None,
                "result_url": result_url,
            }
        )

    incomplete_exam_data = None
    if available_exams.exists():
        first_exam = available_exams.first()
        sub_title = first_exam.title
        group = first_exam.groups.first()
        if group:
            sub_title = f"{group.title} / {first_exam.title}"
        incomplete_exam_data = {
            "title": "তুমি একটি পরীক্ষা অসম্পূর্ণ রেখেছো",
            "subject": sub_title,
            "time_str": f"{first_exam.duration_minutes or 20}:05",
            "url": first_exam.get_absolute_url(),
        }

    leaderboard_top_attempts = (
        ExamAttempt.objects.filter(exam__is_published=True)
        .select_related("student", "exam")
        .order_by("-score", "time_taken_seconds")[:10]
    )
    leaderboard_top_students = []
    for idx, att in enumerate(leaderboard_top_attempts, start=1):
        full_name = (
            att.student.get_full_name()
            or att.student.first_name
            or att.student.email.split("@")[0]
        )
        leaderboard_top_students.append(
            {
                "rank": idx,
                "name": full_name,
                "score": str(att.score).rstrip("0").rstrip("."),
                "total_marks": att.total_marks,
                "initial": full_name[:1].upper() if full_name else "S",
                "exam_title": att.exam.title if att.exam else "মডেল টেস্ট",
            }
        )
    if len(leaderboard_top_students) < 7:
        sample_top = [
            {"rank": 1, "name": "Md Abid Hasan", "score": "৯৮.৭৫", "initial": "M"},
            {
                "rank": 2,
                "name": "Anonnya Rahaman Moyne",
                "score": "৯৭.৫",
                "initial": "A",
            },
            {"rank": 3, "name": "Piash", "score": "৯০.০০", "initial": "P"},
            {"rank": 4, "name": "Abir Abdullah", "score": "৮৮.৫", "initial": "A"},
            {"rank": 5, "name": "Afroza Akter Dina", "score": "৮৫.৭৫", "initial": "A"},
            {"rank": 6, "name": "Sazir Shahnawaz", "score": "৮২.০০", "initial": "S"},
            {"rank": 7, "name": "Sumaiya saimun", "score": "৮২.০০", "initial": "S"},
        ]
        leaderboard_top_students.extend(sample_top[len(leaderboard_top_students) :])

    has_phone = bool(getattr(request.user, "phone", None))
    has_inst = bool(getattr(request.user, "institution_name", None))
    has_avatar = bool(getattr(request.user, "avatar", None))
    setup_checks = {
        "profile": has_phone or bool(request.user.first_name),
        "institution": has_inst,
        "avatar": has_avatar,
        "mock_exams": total_exams_taken >= 2,
        "practice_exams": total_exams_taken >= 1,
    }
    completed_checks = sum(1 for v in setup_checks.values() if v)
    setup_percent = max(17, int((completed_checks / len(setup_checks)) * 100))

    exam_groups_qs = ExamGroup.objects.filter(
        is_published=True, show_on_student_dashboard=True
    )
    exam_cats_qs = ExamCategory.objects.filter(is_active=True)
    if tenant:
        exam_groups_qs = exam_groups_qs.filter(tenant=tenant)
        exam_cats_qs = exam_cats_qs.filter(tenant=tenant)
    all_exam_groups = exam_groups_qs.prefetch_related(
        "exams", "subgroups", "category"
    ).order_by("id")
    exam_categories = exam_cats_qs.order_by("order", "id")
    model_test_exam_groups = [
        g
        for g in all_exam_groups
        if not g.category or g.category.category_type == "model_test"
    ]
    institutional_exam_groups = [
        g
        for g in all_exam_groups
        if g.category and g.category.category_type == "institutional"
    ]
    subject_wise_exam_groups = [
        g
        for g in all_exam_groups
        if g.category and g.category.category_type == "subject_wise"
    ]
    academic_subjects = (
        QuestionSubject.objects.filter(is_active=True)
        .prefetch_related("papers__chapters")
        .order_by("order", "id")
    )
    preset_exams = PresetExam.objects.filter(is_active=True).order_by("order", "id")

    # Mistake Notebook: collect recent wrong MCQ answers from student's exam attempts
    mistake_notebook = []
    seen_q_ids = set()
    for att in exam_attempts_qs.select_related("exam").order_by("-submitted_at")[:10]:
        ans_map = getattr(att, "answers_json", None) or {}
        if not isinstance(ans_map, dict) or not ans_map:
            continue
        q_objs = {str(q.id): q for q in att.exam.questions.filter(question_type="mcq")}
        for q_id_str, chosen in ans_map.items():
            q_obj = q_objs.get(str(q_id_str))
            if q_obj and chosen and chosen != q_obj.correct_answer and q_obj.id not in seen_q_ids:
                seen_q_ids.add(q_obj.id)
                mistake_notebook.append({
                    "exam_title": att.exam.title,
                    "question": q_obj,
                    "chosen": chosen,
                })
                if len(mistake_notebook) >= 20:
                    break
        if len(mistake_notebook) >= 20:
            break

    return render(
        request,
        "courses/frontend/student_dashboard.html",
        {
            "mistake_notebook": mistake_notebook,
            "today_exams_data": today_exams_data,
            "incomplete_exam_data": incomplete_exam_data,
            "leaderboard_top_students": leaderboard_top_students,
            "setup_percent": setup_percent,
            "setup_checks": setup_checks,
            "all_exam_groups": all_exam_groups,
            "model_test_exam_groups": model_test_exam_groups,
            "institutional_exam_groups": institutional_exam_groups,
            "subject_wise_exam_groups": subject_wise_exam_groups,
            "exam_categories": exam_categories,
            "academic_subjects": academic_subjects,
            "preset_exams": preset_exams,
            "streak_count": 0,
            "points_count": 0,
            "active_tab": active_tab,
            "feed_posts": feed_posts,
            "user_liked_feed_ids": user_liked_feed_ids,
            "enrolled_courses_data": enrolled_courses_data,
            "enrolled_course_ids": set(enrolled_course_ids),
            "total_enrolled": total_enrolled,
            "completed_courses_count": completed_courses_count,
            "in_progress_courses_count": in_progress_courses_count,
            "total_lessons_completed": total_lessons_completed,
            "overall_progress": overall_progress,
            "total_exams_taken": total_exams_taken,
            "passed_exams_count": passed_exams_count,
            "recent_exam_attempts": recent_exam_attempts,
            "avg_exam_score": avg_exam_score,
            "routines": routines,
            "results": results,
            "available_exams": available_exams,
            "enrolled_exam_groups": enrolled_exam_groups_qs,
            "support_threads": support_threads,
            "selected_thread": selected_thread,
            "invoices": invoices,
            "orders": orders,
            "clubs": clubs,
            "selected_club": selected_club,
            "user_joined_club_ids": user_joined_club_ids,
            "user_liked_club_post_ids": user_liked_club_post_ids,
            "available_courses": available_courses,
            "available_books": available_books,
            "tenant": tenant,
            "branding": tenant.branding if tenant else {},
        },
    )


# ==========================================


# 📚 BOOKS / PUBLICATIONS (বইসমূহ) VIEWS


# ==========================================


def book_list(request):
    """Public catalog of all published books for the active tenant."""

    search_query = request.GET.get("q", "").strip()
    price_filter = request.GET.get("price", "all").strip()
    sort_by = request.GET.get("sort", "featured").strip()

    books = Book.objects.all()

    if search_query:
        books = books.filter(
            Q(title__icontains=search_query) | Q(author__icontains=search_query)
        )
    if price_filter == "free":
        books = books.filter(price=0)
    elif price_filter == "paid":
        books = books.filter(price__gt=0)

    if sort_by == "newest":
        books = books.order_by("-created_at")
    elif sort_by == "price_low":
        books = books.order_by("price", "-created_at")
    else:
        books = books.order_by("-is_featured", "-created_at")

    return render(
        request,
        "courses/frontend/books/list.html",
        {
            "books": books,
            "search_query": search_query,
            "price_filter": price_filter,
            "sort_by": sort_by,
        },
    )


def mcq_list_view(request):
    """Public storefront catalog of all published MCQ Exam Groups & Single MCQs with filters."""

    search_query = request.GET.get("q", "").strip()
    category_id = request.GET.get("category", "").strip()
    item_type = request.GET.get("type", "all").strip()
    price_filter = request.GET.get("price", "all").strip()

    exam_groups = (
        ExamGroup.objects.filter(
            is_published=True, show_on_frontend=True, parent__isnull=True
        )
        .select_related("category")
        .prefetch_related("exams")
        .order_by("-created_at")
    )
    single_exams = (
        Exam.objects.filter(is_published=True, show_on_frontend=True)
        .prefetch_related("questions")
        .order_by("-created_at")
    )

    if search_query:
        exam_groups = exam_groups.filter(
            Q(title__icontains=search_query) | Q(description__icontains=search_query)
        )
        single_exams = single_exams.filter(
            Q(title__icontains=search_query) | Q(description__icontains=search_query)
        )

    if category_id and category_id.isdigit():
        exam_groups = exam_groups.filter(category_id=int(category_id))
        single_exams = single_exams.none()

    if price_filter == "free":
        exam_groups = exam_groups.filter(is_free=True)
        single_exams = single_exams.filter(is_free=True)
    elif price_filter == "paid":
        exam_groups = exam_groups.filter(is_free=False)
        single_exams = single_exams.filter(is_free=False)

    if item_type == "group":
        single_exams = single_exams.none()
    elif item_type == "single":
        exam_groups = exam_groups.none()

    categories = ExamCategory.objects.all().order_by("order", "id")

    return render(
        request,
        "courses/frontend/mcq_list.html",
        {
            "exam_groups": exam_groups,
            "single_exams": single_exams,
            "categories": categories,
            "search_query": search_query,
            "category_id": category_id,
            "item_type": item_type,
            "price_filter": price_filter,
        },
    )


def book_detail(request, slug):
    """Detailed preview and order page for a specific book."""

    slug_variants = get_slug_variants(slug)

    book = get_object_or_404(Book, slug__in=slug_variants)

    related_books = Book.objects.exclude(id=book.id)[:4]

    return render(
        request,
        "courses/frontend/books/detail.html",
        {
            "book": book,
            "related_books": related_books,
        },
    )


# ==========================================


# 🎁 FREE RESOURCES (ফ্রি রিসোর্স) VIEWS


# ==========================================


def resource_list(request):
    """Public hub for free downloadable notes, model tests, and suggestions."""

    category_filter = request.GET.get("category", "")

    type_filter = request.GET.get("type", "")

    search_query = request.GET.get("q", "").strip()

    resources = FreeResource.objects.filter(is_published=True).order_by("-created_at")

    if category_filter:
        resources = resources.filter(category=category_filter)

    if type_filter:
        resources = resources.filter(resource_type=type_filter)

    if search_query:
        resources = resources.filter(title__icontains=search_query) | resources.filter(
            description__icontains=search_query
        )

    # Distinct categories for tab filters

    categories = (
        FreeResource.objects.filter(is_published=True)
        .values_list("category", flat=True)
        .distinct()
    )

    return render(
        request,
        "courses/frontend/resources/list.html",
        {
            "resources": resources,
            "categories": categories,
            "selected_category": category_filter,
            "selected_type": type_filter,
            "search_query": search_query,
            "resource_types": FreeResource.ResourceType.choices,
        },
    )


def resource_download(request, slug):
    """Increments download count and redirects to download file or external link."""

    slug_variants = get_slug_variants(slug)

    resource = get_object_or_404(
        FreeResource, slug__in=slug_variants, is_published=True
    )

    resource.download_count += 1

    resource.save(update_fields=["download_count"])

    download_url = resource.get_download_link

    if download_url and download_url != "#":
        return redirect(download_url)

    return redirect("courses:resources_list")


# ==========================================


# 📝 BLOG / ARTICLES (ব্লগ) VIEWS


# ==========================================


def blog_list(request):
    """Public blog article directory for the active tenant."""

    category_filter = request.GET.get("category", "")

    search_query = request.GET.get("q", "").strip()

    posts = BlogPost.objects.filter(is_published=True).order_by("-created_at")

    if category_filter:
        posts = posts.filter(category=category_filter)

    if search_query:
        posts = posts.filter(title__icontains=search_query) | posts.filter(
            content__icontains=search_query
        )

    categories = (
        BlogPost.objects.filter(is_published=True)
        .values_list("category", flat=True)
        .distinct()
    )

    featured_post = posts.first() if not category_filter and not search_query else None

    remaining_posts = posts.exclude(id=featured_post.id) if featured_post else posts

    return render(
        request,
        "courses/frontend/blog/list.html",
        {
            "posts": remaining_posts,
            "featured_post": featured_post,
            "categories": categories,
            "selected_category": category_filter,
            "search_query": search_query,
        },
    )


def blog_detail(request, slug):
    """Full reading view for an individual blog post."""

    slug_variants = get_slug_variants(slug)

    post = get_object_or_404(BlogPost, slug__in=slug_variants, is_published=True)

    post.views_count += 1

    post.save(update_fields=["views_count"])

    recent_posts = BlogPost.objects.filter(is_published=True).exclude(id=post.id)[:3]

    return render(
        request,
        "courses/frontend/blog/detail.html",
        {
            "post": post,
            "recent_posts": recent_posts,
        },
    )


# ==========================================


# 🛠️ INSTRUCTOR STUDIO MANAGERS


# ==========================================


def _check_tenant_admin(request):
    """Helper to verify creator/admin/instructor access."""
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return False
    tenant = getattr(request, "tenant", None)
    if not tenant:
        return False
    if tenant.owner == request.user or request.user.is_superuser:
        return True
    membership = (
        TenantMembership.objects.unscoped()
        .filter(tenant=tenant, user=request.user)
        .first()
    )
    return bool(
        membership
        and membership.role
        in [TenantMembership.Role.ADMIN, TenantMembership.Role.INSTRUCTOR]
    )


def manage_books_view(request):
    """Studio page to manage published books."""

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin permission required.")

    tenant = getattr(request, "tenant", None)

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "create":
            title = request.POST.get("title", "").strip()

            subtitle = request.POST.get("subtitle", "").strip()

            author = request.POST.get("author", "একাডেমি ফ্যাকাল্টি").strip()

            price = request.POST.get("price", "0") or "0"

            discount_price = request.POST.get("discount_price") or None

            edition = request.POST.get("edition", "২০২৬ সংস্করণ").strip()

            pages = int(request.POST.get("pages", 0) or 0)

            in_stock = request.POST.get("in_stock") == "on"

            description = request.POST.get("description", "").strip()

            cover_url = request.POST.get("cover_url", "").strip()

            buy_url = request.POST.get("buy_url", "").strip()

            base_slug = slugify(title) or f"book-{int(timezone.now().timestamp())}"

            slug = base_slug

            counter = 1

            while Book.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{counter}"

                counter += 1

            book = Book.objects.create(
                tenant=tenant,
                title=title,
                subtitle=subtitle,
                slug=slug,
                author=author,
                price=price,
                discount_price=discount_price,
                edition=edition,
                pages=pages,
                in_stock=in_stock,
                description=description,
                cover_url=cover_url,
                buy_url=buy_url,
            )

            if "cover_image" in request.FILES:
                book.cover_image = request.FILES["cover_image"]

                book.save(update_fields=["cover_image"])

            messages.success(request, f"বই '{title}' সফলভাবে যুক্ত হয়েছে!")

        elif action == "delete":
            book_id = request.POST.get("book_id")

            Book.objects.filter(id=book_id).delete()

            messages.success(request, "বইটি ডিলিট করা হয়েছে।")

        return redirect("courses:manage_books")

    books = Book.objects.all().order_by("-created_at")

    return render(
        request,
        "courses/backend/manage_books.html",
        {
            "books": books,
            "tenant": tenant,
        },
    )


@login_required
def manage_resources_view(request):
    """Studio page to manage downloadable free resources."""

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin permission required.")

    tenant = getattr(request, "tenant", None)

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "create":
            title = request.POST.get("title", "").strip()

            category = request.POST.get("category", "এইচএসসি ও ভর্তি").strip()

            resource_type = request.POST.get(
                "resource_type", FreeResource.ResourceType.PDF_NOTE
            )

            file_url = request.POST.get("file_url", "").strip()

            video_url = request.POST.get("video_url", "").strip()

            description = request.POST.get("description", "").strip()

            base_slug = slugify(title) or f"res-{int(timezone.now().timestamp())}"

            slug = base_slug

            counter = 1

            while FreeResource.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{counter}"

                counter += 1

            resource = FreeResource.objects.create(
                tenant=tenant,
                title=title,
                slug=slug,
                category=category,
                resource_type=resource_type,
                file_url=file_url,
                video_url=video_url,
                description=description,
                is_published=True,
            )

            if "file" in request.FILES:
                resource.file = request.FILES["file"]

                resource.save(update_fields=["file"])

            messages.success(request, f"রিসোর্স '{title}' সফলভাবে আপলোড হয়েছে!")

        elif action == "delete":
            res_id = request.POST.get("resource_id")

            FreeResource.objects.filter(id=res_id).delete()

            messages.success(request, "রিসোর্সটি ডিলিট করা হয়েছে।")

        return redirect("courses:manage_resources")

    resources = FreeResource.objects.all().order_by("-created_at")

    return render(
        request,
        "courses/backend/manage_resources.html",
        {
            "resources": resources,
            "resource_types": FreeResource.ResourceType.choices,
            "tenant": tenant,
        },
    )


@login_required
def manage_blog_view(request):
    """Studio page to manage blog articles."""

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin permission required.")

    tenant = getattr(request, "tenant", None)

    if request.method == "POST":
        action = request.POST.get("action")

        if action == "create":
            title = request.POST.get("title", "").strip()

            category = request.POST.get("category", "ভর্তি প্রস্তুতি").strip()

            author_name = request.POST.get("author_name", "একাডেমি টিম").strip()

            excerpt = request.POST.get("excerpt", "").strip()

            content = request.POST.get("content", "").strip()

            cover_url = request.POST.get("cover_url", "").strip()

            base_slug = slugify(title) or f"post-{int(timezone.now().timestamp())}"

            slug = base_slug

            counter = 1

            while BlogPost.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{counter}"

                counter += 1

            post = BlogPost.objects.create(
                tenant=tenant,
                title=title,
                slug=slug,
                category=category,
                author_name=author_name,
                excerpt=excerpt,
                content=content,
                cover_url=cover_url,
                is_published=True,
            )

            if "cover_image" in request.FILES:
                post.cover_image = request.FILES["cover_image"]

                post.save(update_fields=["cover_image"])

            messages.success(request, f"ব্লগ পোস্ট '{title}' প্রকাশিত হয়েছে!")

        elif action == "delete":
            post_id = request.POST.get("post_id")

            BlogPost.objects.filter(id=post_id).delete()

            messages.success(request, "ব্লগ পোস্ট ডিলিট করা হয়েছে।")

        return redirect("courses:manage_blog")

    posts = BlogPost.objects.all().order_by("-created_at")

    return render(
        request,
        "courses/backend/manage_blog.html",
        {
            "posts": posts,
            "tenant": tenant,
        },
    )


# =====================================================================


# 📚 CURRICULUM BUILDER (MODULES & LESSONS CRUD)


# =====================================================================


@login_required
def course_curriculum_builder(request, course_id):
    """



    Dedicated visual builder for Course Modules and Lessons.



    Supports creating, editing, reordering, and deleting modules and lessons.



    """

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)

    course = get_object_or_404(
        Course.objects.prefetch_related("modules__lessons"), id=course_id
    )

    if request.method == "POST":
        action = request.POST.get("action")

        # 1. Create Module

        if action == "create_module":
            title = request.POST.get("title", "").strip()

            description = request.POST.get("description", "").strip()

            order = int(request.POST.get("order", 0) or 0)

            if not order:
                order = course.modules.count() + 1

            if title:
                Module.objects.create(
                    tenant=tenant,
                    course=course,
                    title=title,
                    description=description,
                    order=order,
                )

                messages.success(request, f"মডিউল '{title}' সফলভাবে যুক্ত হয়েছে!")

        # 2. Update Module

        elif action == "update_module":
            module_id = request.POST.get("module_id")

            module = get_object_or_404(Module, id=module_id, course=course)

            module.title = request.POST.get("title", module.title).strip()

            module.description = request.POST.get(
                "description", module.description
            ).strip()

            module.order = int(request.POST.get("order", module.order) or module.order)

            module.save()

            messages.success(request, f"মডিউল '{module.title}' আপডেট হয়েছে!")

        # 3. Delete Module

        elif action == "delete_module":
            module_id = request.POST.get("module_id")

            module = get_object_or_404(Module, id=module_id, course=course)

            mod_title = module.title

            module.delete()

            messages.success(request, f"মডিউল '{mod_title}' মুছে ফেলা হয়েছে।")

        # 4. Create Lesson

        elif action == "create_lesson":
            module_id = request.POST.get("module_id")

            module = get_object_or_404(Module, id=module_id, course=course)

            title = request.POST.get("title", "").strip()

            content_type = request.POST.get("content_type", Lesson.ContentType.VIDEO)

            video_url = request.POST.get("video_url", "").strip()

            content = (
                request.POST.get("content_text", "").strip()
                or request.POST.get("content", "").strip()
            )

            duration_minutes = int(request.POST.get("duration_minutes", 0) or 0)

            is_preview = (
                request.POST.get("is_preview") == "on"
                or request.POST.get("is_preview") == "true"
            )

            order = int(request.POST.get("order", 0) or 0)

            if not order:
                order = module.lessons.count() + 1

            if title:
                base_slug = (
                    slugify(title) or f"lesson-{int(timezone.now().timestamp())}"
                )

                slug = base_slug

                counter = 1

                while Lesson.objects.filter(slug=slug).exists():
                    slug = f"{base_slug}-{counter}"

                    counter += 1

                Lesson.objects.create(
                    tenant=tenant,
                    module=module,
                    title=title,
                    slug=slug,
                    content_type=content_type,
                    video_url=video_url,
                    content=content,
                    duration_minutes=duration_minutes,
                    is_preview=is_preview,
                    order=order,
                )

                messages.success(request, f"লেসন '{title}' সফলভাবে যুক্ত হয়েছে!")

        # 5. Update Lesson

        elif action == "update_lesson":
            lesson_id = request.POST.get("lesson_id")

            lesson = get_object_or_404(Lesson, id=lesson_id, module__course=course)

            lesson.title = request.POST.get("title", lesson.title).strip()

            lesson.content_type = request.POST.get("content_type", lesson.content_type)

            lesson.video_url = request.POST.get("video_url", lesson.video_url).strip()

            lesson.content = (
                request.POST.get("content_text", lesson.content).strip()
                or request.POST.get("content", lesson.content).strip()
            )

            duration_minutes = int(
                request.POST.get("duration_minutes", lesson.duration_minutes)
                or lesson.duration_minutes
            )

            lesson.duration_minutes = duration_minutes

            lesson.is_preview = (
                request.POST.get("is_preview") == "on"
                or request.POST.get("is_preview") == "true"
            )

            lesson.order = int(request.POST.get("order", lesson.order) or lesson.order)

            lesson.save()

            messages.success(request, f"লেসন '{lesson.title}' আপডেট হয়েছে!")

        # 6. Delete Lesson

        elif action == "delete_lesson":
            lesson_id = request.POST.get("lesson_id")

            lesson = get_object_or_404(Lesson, id=lesson_id, module__course=course)

            les_title = lesson.title

            lesson.delete()

            messages.success(request, f"লেসন '{les_title}' মুছে ফেলা হয়েছে।")

        return redirect(
            reverse("courses:course_curriculum", kwargs={"course_id": course.id})
        )

    return render(
        request,
        "courses/backend/curriculum_builder.html",
        {
            "course": course,
            "tenant": tenant,
            "content_types": Lesson.ContentType.choices,
        },
    )


# =====================================================================


# 📝 MCQ EXAM STUDIO (EXAM CRUD & QUESTION BUILDER)


# =====================================================================


@login_required
def manage_exams_view(request):
    """



    Studio page to manage all online MCQ exams in this academy.



    Supports Create, Update, Delete Exam actions.



    """

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)

    if request.method == "POST":
        action = request.POST.get("action")

        # 1. Create Exam

        if action == "create_exam":
            title = request.POST.get("title", "").strip()

            description = request.POST.get("description", "").strip()

            course_id = request.POST.get("course_id")

            duration_minutes = int(request.POST.get("duration_minutes", 30) or 30)

            pass_mark = float(request.POST.get("pass_mark", 40) or 40)

            negative_mark = float(
                request.POST.get("negative_mark_per_question", 0.25) or 0.25
            )

            is_published = (
                request.POST.get("is_published") == "on"
                or request.POST.get("is_published") == "true"
            )

            course = Course.objects.filter(id=course_id).first() if course_id else None

            if not title:
                messages.error(request, "পরীক্ষার শিরোনাম প্রদান করা আবশ্যক।")

                return redirect("courses:manage_exams")

            import secrets

            custom_slug = request.POST.get("slug", "").strip()

            if custom_slug:
                base_slug = (
                    bangla_slugify(custom_slug) or f"exam-{secrets.token_hex(4)}"
                )

            else:
                base_slug = bangla_slugify(title) or f"exam-{secrets.token_hex(4)}"

            slug = base_slug

            counter = 1

            while Exam.objects.filter(tenant=tenant, slug=slug).exists():
                slug = f"{base_slug}-{counter}"

                counter += 1

            exam = Exam.objects.create(
                tenant=tenant,
                course=course,
                title=title,
                slug=slug,
                description=description,
                duration_minutes=duration_minutes,
                pass_mark=pass_mark,
                negative_mark_per_question=negative_mark,
                show_pass_mark=(
                    request.POST.get("show_pass_mark") in ["on", "true", "1"]
                ),
                show_negative_mark=(
                    request.POST.get("show_negative_mark") in ["on", "true", "1"]
                ),
                thumbnail=request.FILES.get("thumbnail"),
                thumbnail_url=request.POST.get("thumbnail_url", "").strip(),
                is_published=is_published,
                is_free=request.POST.get("is_free") in ["on", "true", "1"]
                if "is_free" in request.POST
                else True,
                price=float(request.POST.get("price", 0) or 0),
                show_on_frontend=request.POST.get("show_on_frontend")
                in ["on", "true", "1"],
                show_on_student_dashboard=request.POST.get("show_on_student_dashboard")
                in ["on", "true", "1"],
                shuffle_questions=request.POST.get("shuffle_questions") in ["on", "true", "1"],
                shuffle_options=request.POST.get("shuffle_options") in ["on", "true", "1"],
                enable_tab_switch_warning=request.POST.get("enable_tab_switch_warning") in ["on", "true", "1"],
            )

            messages.success(
                request, f"🎉 পরীক্ষা '{title}' সফলভাবে তৈরি হয়েছে! এখন প্রশ্ন যুক্ত করুন।"
            )

            return redirect(
                reverse("courses:exam_builder", kwargs={"exam_id": exam.id})
            )

        # 2. Update Exam

        elif action == "update_exam":
            exam_id = request.POST.get("exam_id")

            exam = get_object_or_404(Exam, id=exam_id)

            exam.title = request.POST.get("title", exam.title).strip()

            custom_slug = request.POST.get("slug", "").strip()

            if custom_slug:
                new_slug = bangla_slugify(custom_slug)

                if new_slug and new_slug != exam.slug:
                    test_slug = new_slug

                    counter = 1

                    while (
                        Exam.objects.filter(tenant=tenant, slug=test_slug)
                        .exclude(id=exam.id)
                        .exists()
                    ):
                        test_slug = f"{new_slug}-{counter}"

                        counter += 1

                    exam.slug = test_slug

            exam.description = request.POST.get("description", exam.description).strip()

            course_id = request.POST.get("course_id")

            exam.course = (
                Course.objects.filter(id=course_id).first() if course_id else None
            )

            exam.duration_minutes = int(
                request.POST.get("duration_minutes", exam.duration_minutes)
                or exam.duration_minutes
            )

            exam.pass_mark = float(
                request.POST.get("pass_mark", exam.pass_mark) or exam.pass_mark
            )

            exam.negative_mark_per_question = float(
                request.POST.get(
                    "negative_mark_per_question", exam.negative_mark_per_question
                )
                or exam.negative_mark_per_question
            )

            exam.show_pass_mark = request.POST.get("show_pass_mark") in [
                "on",
                "true",
                "1",
            ]

            exam.show_negative_mark = request.POST.get("show_negative_mark") in [
                "on",
                "true",
                "1",
            ]

            if "thumbnail" in request.FILES:
                exam.thumbnail = request.FILES["thumbnail"]

            if "thumbnail_url" in request.POST:
                exam.thumbnail_url = request.POST.get("thumbnail_url", "").strip()

            exam.is_published = request.POST.get("is_published") in ["on", "true", "1"]
            exam.is_free = (
                request.POST.get("is_free") in ["on", "true", "1"]
                if "is_free" in request.POST
                else exam.is_free
            )
            if "price" in request.POST:
                exam.price = float(request.POST.get("price", exam.price) or 0)
            exam.show_on_frontend = request.POST.get("show_on_frontend") in [
                "on",
                "true",
                "1",
            ]
            exam.show_on_student_dashboard = request.POST.get(
                "show_on_student_dashboard"
            ) in ["on", "true", "1"]
            exam.shuffle_questions = request.POST.get("shuffle_questions") in ["on", "true", "1"]
            exam.shuffle_options = request.POST.get("shuffle_options") in ["on", "true", "1"]
            exam.enable_tab_switch_warning = request.POST.get("enable_tab_switch_warning") in ["on", "true", "1"]

            exam.save()

            messages.success(request, f"পরীক্ষা '{exam.title}' আপডেট হয়েছে!")

            return redirect("courses:manage_exams")

        # 3. Delete Exam

        elif action == "delete_exam":
            exam_id = request.POST.get("exam_id")

            exam = get_object_or_404(Exam, id=exam_id)

            exam_title = exam.title

            exam.delete()

            messages.success(request, f"পরীক্ষা '{exam_title}' মুছে ফেলা হয়েছে।")

            return redirect("courses:manage_exams")

        # 4. Create Exam Group

        elif action == "create_exam_group":
            title = request.POST.get("title", "").strip()

            custom_slug = request.POST.get("slug", "").strip()

            description = request.POST.get("description", "").strip()

            is_free = (
                request.POST.get("is_free") == "on"
                or request.POST.get("is_free") == "true"
            )

            price = float(request.POST.get("price", 0) or 0)

            discount_price_raw = request.POST.get("discount_price")

            discount_price = float(discount_price_raw) if discount_price_raw else None

            thumbnail = request.FILES.get("thumbnail")

            thumbnail_url = request.POST.get("thumbnail_url", "").strip()

            parent_id = request.POST.get("parent_id")
            parent_group = None
            if parent_id:
                try:
                    parent_group = ExamGroup.objects.get(id=parent_id)
                except ExamGroup.DoesNotExist:
                    parent_group = None

            category_id = request.POST.get("category_id")
            category = (
                ExamCategory.objects.filter(id=category_id).first()
                if category_id
                else None
            )
            stream_target = (
                request.POST.get("stream_target", "versity").strip() or "versity"
            )
            gradient_color = (
                request.POST.get("gradient_color", "blue").strip() or "blue"
            )
            institution_logo = request.POST.get("institution_logo", "").strip()

            is_published = request.POST.get("is_published") in ["on", "true", "1"]

            exam_ids = request.POST.getlist("exam_ids")

            if not title:
                messages.error(request, "এক্সাম গ্রুপের শিরোনাম প্রদান করা আবশ্যক।")

                return redirect("courses:manage_exams")

            import secrets

            if custom_slug:
                base_slug = (
                    bangla_slugify(custom_slug) or f"group-{secrets.token_hex(4)}"
                )

            else:
                base_slug = bangla_slugify(title) or f"group-{secrets.token_hex(4)}"

            slug = base_slug

            counter = 1

            while ExamGroup.objects.filter(tenant=tenant, slug=slug).exists():
                slug = f"{base_slug}-{counter}"

                counter += 1

            group = ExamGroup.objects.create(
                tenant=tenant,
                parent=parent_group,
                category=category,
                stream_target=stream_target,
                gradient_color=gradient_color,
                institution_logo=institution_logo,
                title=title,
                slug=slug,
                description=description,
                is_free=is_free,
                price=price,
                discount_price=discount_price,
                thumbnail=thumbnail,
                thumbnail_url=thumbnail_url,
                is_published=is_published,
                show_on_frontend=request.POST.get("show_on_frontend")
                in ["on", "true", "1"],
                show_on_student_dashboard=request.POST.get("show_on_student_dashboard")
                in ["on", "true", "1"],
                shuffle_questions=request.POST.get("shuffle_questions") in ["on", "true", "1"],
                shuffle_options=request.POST.get("shuffle_options") in ["on", "true", "1"],
                enable_tab_switch_warning=request.POST.get("enable_tab_switch_warning") in ["on", "true", "1"],
            )

            if exam_ids:
                group.exams.set(Exam.objects.filter(id__in=exam_ids))

            messages.success(request, f"🎉 এক্সাম গ্রুপ '{title}' সফলভাবে তৈরি হয়েছে!")

            return redirect("courses:manage_exams")

        # 5. Update Exam Group

        elif action == "update_exam_group":
            group_id = request.POST.get("group_id")

            group = get_object_or_404(ExamGroup, id=group_id)

            group.title = request.POST.get("title", group.title).strip()

            custom_slug = request.POST.get("slug", "").strip()

            if custom_slug:
                new_slug = bangla_slugify(custom_slug)

                if new_slug and new_slug != group.slug:
                    test_slug = new_slug

                    counter = 1

                    while (
                        ExamGroup.objects.filter(tenant=tenant, slug=test_slug)
                        .exclude(id=group.id)
                        .exists()
                    ):
                        test_slug = f"{new_slug}-{counter}"

                        counter += 1

                    group.slug = test_slug

            category_id = request.POST.get("category_id")
            if category_id:
                group.category = ExamCategory.objects.filter(id=category_id).first()
            elif "category_id" in request.POST:
                group.category = None
            if "stream_target" in request.POST:
                group.stream_target = request.POST.get("stream_target")
            if "gradient_color" in request.POST:
                group.gradient_color = request.POST.get("gradient_color")
            if "institution_logo" in request.POST:
                group.institution_logo = request.POST.get(
                    "institution_logo", ""
                ).strip()
            group.description = request.POST.get(
                "description", group.description
            ).strip()

            group.is_free = (
                request.POST.get("is_free") == "on"
                or request.POST.get("is_free") == "true"
            )

            group.price = float(request.POST.get("price", group.price) or group.price)

            discount_price_raw = request.POST.get("discount_price")

            group.discount_price = (
                float(discount_price_raw) if discount_price_raw else None
            )

            if "thumbnail" in request.FILES:
                group.thumbnail = request.FILES["thumbnail"]

            if "thumbnail_url" in request.POST:
                group.thumbnail_url = request.POST.get("thumbnail_url", "").strip()

            parent_id = request.POST.get("parent_id")
            if parent_id:
                try:
                    p_obj = ExamGroup.objects.get(id=parent_id)
                    # avoid self-parenting
                    if p_obj.id != group.id:
                        group.parent = p_obj
                except ExamGroup.DoesNotExist:
                    group.parent = None
            else:
                group.parent = None

            group.is_published = request.POST.get("is_published") in ["on", "true", "1"]
            group.show_on_frontend = request.POST.get("show_on_frontend") in [
                "on",
                "true",
                "1",
            ]
            group.show_on_student_dashboard = request.POST.get(
                "show_on_student_dashboard"
            ) in ["on", "true", "1"]

            exam_ids = request.POST.getlist("exam_ids")

            group.exams.set(Exam.objects.filter(id__in=exam_ids))

            group.save()

            messages.success(request, f"এক্সাম গ্রুপ '{group.title}' আপডেট হয়েছে!")

            return redirect("courses:manage_exams")

        # 6. Delete Exam Group

        # 6. Create Exam Category
        elif action == "create_exam_category":
            name = request.POST.get("name", "").strip()
            cat_type = request.POST.get(
                "category_type", ExamCategory.CategoryType.MODEL_TEST
            )
            order = int(request.POST.get("order", 1) or 1)
            if name:
                base_slug = bangla_slugify(name) or f"cat-{uuid.uuid4().hex[:6]}"
                slug = base_slug
                counter = 1
                while ExamCategory.objects.filter(tenant=tenant, slug=slug).exists():
                    slug = f"{base_slug}-{counter}"
                    counter += 1
                ExamCategory.objects.create(
                    tenant=tenant,
                    name=name,
                    slug=slug,
                    category_type=cat_type,
                    order=order,
                    is_active=True,
                )
                messages.success(request, f"ক্যাটাগরি '{name}' সফলভাবে তৈরি হয়েছে!")
            return redirect("courses:manage_exams")

        # 6.5 Update Exam Category
        elif action == "update_exam_category":
            category_id = request.POST.get("category_id")
            cat = get_object_or_404(ExamCategory, id=category_id, tenant=tenant)
            name = request.POST.get("name", "").strip()
            cat_type = request.POST.get("category_type", cat.category_type)
            order = int(request.POST.get("order", cat.order) or cat.order)
            if name:
                cat.name = name
                cat.category_type = cat_type
                cat.order = order
                cat.save()
                messages.success(request, f"ক্যাটাগরি '{name}' সফলভাবে আপডেট করা হয়েছে!")
            return redirect("courses:manage_exams")

        # 7. Delete Exam Category
        elif action == "delete_exam_category":
            category_id = request.POST.get("category_id")
            cat = get_object_or_404(ExamCategory, id=category_id, tenant=tenant)
            cat_name = cat.name
            cat.delete()
            messages.success(request, f"ক্যাটাগরি '{cat_name}' মুছে ফেলা হয়েছে!")
            return redirect("courses:manage_exams")

        elif action == "delete_exam_group":
            group_id = request.POST.get("group_id")

            group = get_object_or_404(ExamGroup, id=group_id)

            group_title = group.title

            group.delete()

            messages.success(request, f"এক্সাম গ্রুপ '{group_title}' মুছে ফেলা হয়েছে।")

            return redirect("courses:manage_exams")

    active_admin_session = _get_active_admin_session(request, tenant)

    exams = _filter_qs_by_session(
        Exam.objects.all().prefetch_related("questions", "attempts", "course", "groups"),
        active_admin_session,
        has_batch=True,
        date_field="created_at",
    )

    exam_groups = _filter_qs_by_session(
        ExamGroup.objects.all().prefetch_related("exams__questions", "enrollments"),
        active_admin_session,
        has_batch=True,
        date_field="created_at",
    )

    total_questions = sum(e.questions.count() for e in exams)

    courses = _filter_qs_by_session(
        Course.objects.all(),
        active_admin_session,
        has_batch=True,
        date_field="created_at",
    )

    return render(
        request,
        "courses/backend/manage_exams.html",
        {
            "exams": exams,
            "exam_groups": exam_groups,
            "total_questions": total_questions,
            "courses": courses,
            "categories": ExamCategory.objects.all().order_by("order", "name"),
            "tenant": tenant,
        },
    )


@login_required
def exam_form_page_view(request, exam_id=None):
    """Dedicated full-page form for creating or editing a Single MCQ Exam."""
    tenant = getattr(request, "tenant", None)
    if not tenant:
        return HttpResponseForbidden("Valid tenant domain required.")
    if not (
        request.user.is_superuser
        or tenant.owner == request.user
        or TenantMembership.objects.filter(
            tenant=tenant,
            user=request.user,
            role__in=[TenantMembership.Role.INSTRUCTOR, TenantMembership.Role.ADMIN],
        ).exists()
    ):
        return HttpResponseForbidden("Permission denied.")

    exam = get_object_or_404(Exam, id=exam_id) if exam_id else None
    courses = Course.objects.all().order_by("title")
    return render(
        request,
        "courses/backend/exam_form.html",
        {"exam": exam, "courses": courses},
    )


@login_required
def exam_group_form_page_view(request, group_id=None):
    """Dedicated full-page form for creating or editing an Exam Group."""
    tenant = getattr(request, "tenant", None)
    if not tenant:
        return HttpResponseForbidden("Valid tenant domain required.")
    if not (
        request.user.is_superuser
        or tenant.owner == request.user
        or TenantMembership.objects.filter(
            tenant=tenant,
            user=request.user,
            role__in=[TenantMembership.Role.INSTRUCTOR, TenantMembership.Role.ADMIN],
        ).exists()
    ):
        return HttpResponseForbidden("Permission denied.")

    group = get_object_or_404(ExamGroup, id=group_id) if group_id else None
    exams = Exam.objects.all().order_by("-created_at")
    exam_groups = ExamGroup.objects.filter(parent__isnull=True).order_by("title")
    categories = ExamCategory.objects.all().order_by("order", "name")
    selected_exam_ids = list(group.exams.values_list("id", flat=True)) if group else []
    return render(
        request,
        "courses/backend/exam_group_form.html",
        {
            "group": group,
            "exams": exams,
            "exam_groups": exam_groups,
            "categories": categories,
            "selected_exam_ids": selected_exam_ids,
        },
    )


@login_required
def written_exam_form_page_view(request, exam_id=None):
    """Dedicated full-page form for creating or editing a Written Exam."""
    tenant = getattr(request, "tenant", None)
    if not tenant:
        return HttpResponseForbidden("Valid tenant domain required.")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    exam = get_object_or_404(Exam, id=exam_id, exam_type="written") if exam_id else None
    courses = Course.objects.all().order_by("-created_at")
    return render(
        request,
        "courses/backend/written_exam_form.html",
        {"exam": exam, "courses": courses},
    )


def manage_written_exams_view(request):
    """
    Studio page to manage all Written (লিখিত) Exams in this academy.
    Allows creating, editing, and deleting written exams, adding questions,
    and reviewing/grading student handwritten script uploads and answers.
    """
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)

    if request.method == "POST":
        action = request.POST.get("action")

        # 1. Create Written Exam
        if action == "create_written_exam":
            title = request.POST.get("title", "").strip()
            description = request.POST.get("description", "").strip()
            course_id = request.POST.get("course_id")
            duration_minutes = int(request.POST.get("duration_minutes", 60) or 60)
            pass_mark = float(request.POST.get("pass_mark", 40) or 40)
            is_published = request.POST.get("is_published") in ["on", "true", "1"]

            course = Course.objects.filter(id=course_id).first() if course_id else None

            if not title:
                messages.error(request, "লিখিত পরীক্ষার নাম প্রদান করা আবশ্যক।")
                return redirect("courses:manage_written_exams")

            import secrets

            custom_slug = request.POST.get("slug", "").strip()
            if custom_slug:
                base_slug = (
                    bangla_slugify(custom_slug) or f"written-{secrets.token_hex(4)}"
                )
            else:
                base_slug = bangla_slugify(title) or f"written-{secrets.token_hex(4)}"

            slug = base_slug
            counter = 1
            while Exam.objects.filter(slug=slug).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1

            thumbnail = request.FILES.get("thumbnail")
            thumbnail_url = request.POST.get("thumbnail_url", "").strip()

            exam = Exam.objects.create(
                tenant=tenant,
                course=course,
                title=title,
                slug=slug,
                description=description,
                duration_minutes=duration_minutes,
                pass_mark=pass_mark,
                negative_mark_per_question=0.0,
                exam_type="written",
                is_published=is_published,
                thumbnail=thumbnail,
                thumbnail_url=thumbnail_url,
            )
            messages.success(
                request,
                f"🎉 লিখিত পরীক্ষা '{title}' সফলভাবে তৈরি হয়েছে! এখন প্রশ্ন যোগ করুন।",
            )
            return redirect("courses:exam_builder", exam_id=exam.id)

        # 2. Update Written Exam
        elif action == "update_written_exam":
            exam_id = request.POST.get("exam_id")
            exam = get_object_or_404(Exam, id=exam_id)
            exam.title = request.POST.get("title", exam.title).strip()
            exam.description = request.POST.get("description", exam.description).strip()
            exam.duration_minutes = int(
                request.POST.get("duration_minutes", exam.duration_minutes) or 60
            )
            exam.pass_mark = float(request.POST.get("pass_mark", exam.pass_mark) or 40)
            exam.is_published = request.POST.get("is_published") in ["on", "true", "1"]

            course_id = request.POST.get("course_id")
            if course_id:
                exam.course = Course.objects.filter(id=course_id).first()

            if "thumbnail" in request.FILES:
                exam.thumbnail = request.FILES["thumbnail"]
            if "thumbnail_url" in request.POST:
                exam.thumbnail_url = request.POST.get("thumbnail_url", "").strip()

            exam.save()
            messages.success(request, f"লিখিত পরীক্ষা '{exam.title}' তথ্য আপডেট করা হয়েছে।")
            return redirect("courses:manage_written_exams")

        # 3. Delete Written Exam
        elif action == "delete_written_exam":
            exam_id = request.POST.get("exam_id")
            exam = get_object_or_404(Exam, id=exam_id)
            exam_title = exam.title
            exam.delete()
            messages.success(request, f"লিখিত পরীক্ষা '{exam_title}' মুছে ফেলা হয়েছে।")
            return redirect("courses:manage_written_exams")

        # 4. Grade Student Attempt
        elif action == "grade_attempt":
            attempt_id = request.POST.get("attempt_id")
            attempt = get_object_or_404(ExamAttempt, id=attempt_id)
            score = float(request.POST.get("score", 0) or 0)
            feedback = request.POST.get("instructor_feedback", "").strip()

            attempt.score = score
            attempt.instructor_feedback = feedback
            attempt.is_evaluated = True
            if score >= attempt.exam.pass_mark:
                attempt.passed = True
            else:
                attempt.passed = False
            attempt.save()
            messages.success(
                request,
                f"শিক্ষার্থী '{attempt.student.get_full_name() or attempt.student.email}'-এর খাতা সফলভাবে মূল্যায়ন করা হয়েছে! প্রাপ্ত নম্বর: {score}",
            )
            return redirect("courses:manage_written_exams")

    active_admin_session = _get_active_admin_session(request, tenant)

    written_exams = _filter_qs_by_session(
        Exam.objects.filter(exam_type__in=["written", "both"])
        .prefetch_related("questions", "attempts__student", "course")
        .order_by("-id"),
        active_admin_session,
        has_batch=True,
        date_field="created_at",
    )
    total_written_exams = written_exams.count()
    total_written_questions = sum(e.questions.count() for e in written_exams)

    all_written_attempts = (
        ExamAttempt.objects.filter(exam__in=written_exams)
        .select_related("exam", "student")
        .order_by("-id")
    )
    total_scripts_submitted = all_written_attempts.count()
    pending_evaluation = all_written_attempts.filter(is_evaluated=False).count()

    courses = _filter_qs_by_session(
        Course.objects.all(),
        active_admin_session,
        has_batch=True,
        date_field="created_at",
    )

    return render(
        request,
        "courses/backend/manage_written_exams.html",
        {
            "written_exams": written_exams,
            "total_written_exams": total_written_exams,
            "total_written_questions": total_written_questions,
            "total_scripts_submitted": total_scripts_submitted,
            "pending_evaluation": pending_evaluation,
            "all_written_attempts": all_written_attempts,
            "courses": courses,
            "tenant": tenant,
        },
    )


@login_required
def exam_builder_view(request, exam_id):
    """



    Studio Question Bank Builder for an Exam.



    Allows adding, editing, and deleting MCQ questions, options, and explanations.



    """

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)

    exam = get_object_or_404(
        Exam.objects.prefetch_related("questions", "attempts__student"),
        id=exam_id,
        tenant=tenant,
    )

    if request.method == "POST":
        action = request.POST.get("action")

        # 1. Create Question

        if action == "create_question":
            question_text = request.POST.get("question_text", "").strip()
            image_url = request.POST.get("image_url", "").strip()
            image_file = request.FILES.get("image")
            question_type = request.POST.get("question_type", "mcq").lower()

            option_a = request.POST.get("option_a", "").strip()

            option_b = request.POST.get("option_b", "").strip()

            option_c = request.POST.get("option_c", "").strip()

            option_d = request.POST.get("option_d", "").strip()

            correct_option = request.POST.get("correct_option", "A").upper()

            explanation = request.POST.get("explanation", "").strip()

            marks = float(request.POST.get("marks", 1.0) or 1.0)

            order = int(request.POST.get("order", 0) or 0)

            if not order:
                order = exam.questions.count() + 1

            if question_text and (
                question_type == "written" or (option_a and option_b)
            ):
                ExamQuestion.objects.create(
                    tenant=tenant,
                    exam=exam,
                    question_type=question_type,
                    question_text=question_text,
                    image=image_file,
                    image_url=image_url,
                    option_a=option_a,
                    option_b=option_b,
                    option_c=option_c,
                    option_d=option_d,
                    correct_option=correct_option,
                    explanation=explanation,
                    marks=marks,
                    order=order,
                )

                messages.success(request, f"প্রশ্ন #{order} সফলভাবে যুক্ত হয়েছে!")

        # 2. Update Question

        elif action == "update_question":
            question_id = request.POST.get("question_id")

            q = get_object_or_404(ExamQuestion, id=question_id, exam=exam)

            q.question_text = request.POST.get("question_text", q.question_text).strip()

            q.image_url = request.POST.get("image_url", q.image_url).strip()
            if "image" in request.FILES:
                q.image = request.FILES["image"]
            if "question_type" in request.POST:
                q.question_type = request.POST.get(
                    "question_type", q.question_type
                ).lower()

            q.option_a = request.POST.get("option_a", q.option_a).strip()

            q.option_b = request.POST.get("option_b", q.option_b).strip()

            q.option_c = request.POST.get("option_c", q.option_c).strip()

            q.option_d = request.POST.get("option_d", q.option_d).strip()

            q.correct_option = request.POST.get(
                "correct_option", q.correct_option
            ).upper()

            q.explanation = request.POST.get("explanation", q.explanation).strip()

            q.marks = float(request.POST.get("marks", q.marks) or q.marks)

            q.order = int(request.POST.get("order", q.order) or q.order)

            q.save()

            messages.success(request, f"প্রশ্ন #{q.order} আপডেট হয়েছে!")

        # 3. Delete Question

        elif action == "delete_question":
            question_id = request.POST.get("question_id")

            q = get_object_or_404(ExamQuestion, id=question_id, exam=exam)

            q_order = q.order

            q.delete()

            messages.success(request, f"প্রশ্ন #{q_order} মুছে ফেলা হয়েছে।")

        return redirect(reverse("courses:exam_builder", kwargs={"exam_id": exam.id}))

    questions = exam.questions.all().order_by("order", "id")

    recent_attempts = exam.attempts.all().select_related("student")[:20]

    return render(
        request,
        "courses/backend/exam_builder.html",
        {
            "exam": exam,
            "questions": questions,
            "recent_attempts": recent_attempts,
            "tenant": tenant,
            "correct_options": ExamQuestion.CorrectOption.choices,
        },
    )


@login_required
def exam_import_questions_view(request, exam_id):
    """



    Handles bulk import and live interactive preview of MCQ questions



    from uploaded files (.txt, .docx, .csv, .json) or copy-pasted text.



    """

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)

    exam = get_object_or_404(Exam, id=exam_id)

    if request.method != "POST":
        return redirect(reverse("courses:exam_builder", kwargs={"exam_id": exam.id}))

    action = request.POST.get("action", "import")

    is_ajax_preview = (
        request.POST.get("preview_only") == "true"
        or request.headers.get("X-Requested-With") == "XMLHttpRequest"
        and action == "preview"
    )

    file_obj = request.FILES.get("file")

    raw_text = request.POST.get("raw_text", "").strip()

    questions_json_payload = request.POST.get("questions_json", "").strip()

    encoding_mode = request.POST.get("encoding_mode", "auto").strip().lower()

    parsed_questions = []

    # If already parsed and sent back as verified JSON

    if questions_json_payload:
        try:
            import json

            parsed_questions = json.loads(questions_json_payload)

        except Exception:
            parsed_questions = []

    if not parsed_questions:
        parsed_questions = parse_uploaded_file_or_text(
            file_obj=file_obj, raw_text=raw_text, encoding_mode=encoding_mode
        )

    # If this is an AJAX preview request, return JSON

    if is_ajax_preview or action == "preview":
        return JsonResponse(
            {
                "status": "success" if parsed_questions else "error",
                "count": len(parsed_questions),
                "questions": parsed_questions,
                "message": f"{len(parsed_questions)}টি প্রশ্ন সফলভাবে চিহ্নিত করা হয়েছে।"
                if parsed_questions
                else "কোনো প্রশ্ন চিহ্নিত করা যায়নি। ফরম্যাট চেক করুন।",
            }
        )

    # Action is Final Import

    if not parsed_questions:
        messages.error(
            request,
            "কোনো বৈধ MCQ প্রশ্ন পাওয়া যায়নি। অনুগ্রহ করে সঠিক ফরম্যাটে ফাইল আপলোড বা টেক্সট পেস্ট করুন।",
        )

        return redirect(reverse("courses:exam_builder", kwargs={"exam_id": exam.id}))

    import_mode = request.POST.get("import_mode", "append")  # 'append' or 'overwrite'

    if import_mode == "overwrite":
        deleted_count = exam.questions.count()

        exam.questions.all().delete()

        current_order = 0

    else:
        current_order = exam.questions.count()

    created_objs = []

    for q_data in parsed_questions:
        current_order += 1

        created_objs.append(
            ExamQuestion(
                tenant=tenant,
                exam=exam,
                question_text=q_data.get("question_text", ""),
                image_url=q_data.get("image_url", ""),
                option_a=q_data.get("option_a", ""),
                option_b=q_data.get("option_b", ""),
                option_c=q_data.get("option_c", ""),
                option_d=q_data.get("option_d", ""),
                correct_option=q_data.get("correct_option", "A"),
                explanation=q_data.get("explanation", ""),
                marks=float(q_data.get("marks", 1.0) or 1.0),
                order=current_order,
            )
        )

    ExamQuestion.objects.bulk_create(created_objs)

    # Update exam total marks based on calculated questions

    exam.total_marks = exam.calculated_total_marks

    exam.save(update_fields=["total_marks"])

    messages.success(
        request, f"🎉 সফলভাবে {len(created_objs)}টি MCQ প্রশ্ন ইমপোর্ট করা হয়েছে!"
    )

    return redirect(reverse("courses:exam_builder", kwargs={"exam_id": exam.id}))


@login_required
def exam_export_txt_view(request, exam_id):
    """



    Exports exam questions in standard Bengali/English text format.



    """

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    exam = get_object_or_404(Exam.objects.prefetch_related("questions"), id=exam_id)

    content = generate_exam_txt(exam)

    response = HttpResponse(content, content_type="text/plain; charset=utf-8")

    response["Content-Disposition"] = (
        f'attachment; filename="{exam.slug}_questions.txt"'
    )

    return response


@login_required
def exam_export_csv_view(request, exam_id):
    """



    Exports exam questions to CSV format with UTF-8 BOM for Microsoft Excel compatibility.



    """

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    exam = get_object_or_404(Exam.objects.prefetch_related("questions"), id=exam_id)

    content = generate_exam_csv(exam)

    # Include UTF-8-sig BOM so Bengali characters render without corruption in Excel

    response = HttpResponse(
        content.encode("utf-8-sig"), content_type="text/csv; charset=utf-8-sig"
    )

    response["Content-Disposition"] = (
        f'attachment; filename="{exam.slug}_questions.csv"'
    )

    return response


@login_required
def exam_export_json_view(request, exam_id):
    """



    Exports exam questions to JSON format.



    """

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    exam = get_object_or_404(Exam.objects.prefetch_related("questions"), id=exam_id)

    content = generate_exam_json(exam)

    response = HttpResponse(content, content_type="application/json; charset=utf-8")

    response["Content-Disposition"] = (
        f'attachment; filename="{exam.slug}_questions.json"'
    )

    return response


@login_required
def exam_print_paper_view(request, exam_id):
    """



    Renders clean, board-standard 2-column Question Paper layout for printing / PDF saving.



    """

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)

    exam = get_object_or_404(Exam.objects.prefetch_related("questions"), id=exam_id)

    questions = exam.questions.all().order_by("order", "id")

    # Group questions with Bengali numerals and metadata

    formatted_questions = []

    for idx, q in enumerate(questions, 1):
        formatted_questions.append(
            {
                "num_bn": to_bengali_numeral(idx),
                "num_en": idx,
                "q": q,
                "correct_bn": map_letter_to_bengali_option(q.correct_option),
            }
        )

    return render(
        request,
        "courses/backend/exam_print_paper.html",
        {
            "exam": exam,
            "questions": formatted_questions,
            "tenant": tenant,
            "show_answers": request.GET.get("answers") == "1",
        },
    )


# =====================================================================


# 🗂️ MCQ EXAM GROUP / MODEL TEST SERIES VIEWS


# =====================================================================


def exam_group_detail_view(request, group_slug):
    """



    Public landing and model test series dashboard for an ExamGroup.



    Displays custom thumbnail, syllabus, pricing, and all included subject exams.



    """

    tenant = getattr(request, "tenant", None)

    slug_variants = get_slug_variants(group_slug)

    group_qs = ExamGroup.objects.prefetch_related("exams__questions").filter(
        slug__in=slug_variants
    )

    if tenant:
        group = group_qs.filter(tenant=tenant).first() or group_qs.first()

    else:
        group = group_qs.first()

    if not group:
        cleaned_target = slugify(clean_unquoted_slug(group_slug), allow_unicode=True)

        all_groups = (
            ExamGroup.objects.filter(tenant=tenant)
            if tenant
            else ExamGroup.objects.all()
        )

        for g in all_groups:
            if (
                slugify(g.slug, allow_unicode=True) == cleaned_target
                or slugify(g.title, allow_unicode=True) == cleaned_target
                or bangla_slugify(g.slug) == clean_unquoted_slug(group_slug)
                or bangla_slugify(g.title) == clean_unquoted_slug(group_slug)
            ):
                group = g

                break

    if not group:
        raise Http404("No Exam Group matches the given query.")

    is_privileged = False

    if request.user.is_authenticated:
        is_privileged = (
            request.user.is_superuser
            or request.user.is_staff
            or (tenant and getattr(tenant, "owner", None) == request.user)
        )

    if not group.is_published and not is_privileged:
        raise Http404("এই মডেল টেস্ট গ্রুপটি বর্তমানে লাইভ নেই।")

    # Direct exams
    direct_exams = list(
        group.exams.filter(is_published=True).prefetch_related("questions")
    )

    # Nested subgroups (subjects e.g. বাংলা, ইংরেজি, সাধারণ জ্ঞান)
    subgroups_qs = group.subgroups.filter(is_published=True).prefetch_related(
        "exams__questions"
    )
    subgroups_data = []
    all_group_exams = list(direct_exams)

    for sg in subgroups_qs:
        sg_exams = list(
            sg.exams.filter(is_published=True).prefetch_related("questions")
        )
        all_group_exams.extend(sg_exams)
        subgroups_data.append(
            {
                "subgroup": sg,
                "exams": sg_exams,
            }
        )

    # Combined unique list of exams
    seen_ids = set()
    exams = []
    for e in all_group_exams:
        if e.id not in seen_ids:
            seen_ids.add(e.id)
            exams.append(e)

    # Enrollment status

    is_enrolled = False

    attempts_map = {}

    if request.user.is_authenticated:
        if is_privileged:
            is_enrolled = True

        elif group.is_free:
            is_enrolled = ExamGroupEnrollment.objects.filter(
                tenant=tenant, user=request.user, group=group
            ).exists()

        else:
            is_enrolled = ExamGroupEnrollment.objects.filter(
                tenant=tenant, user=request.user, group=group, is_paid=True
            ).exists()

        # Find attempts for exams in this group

        user_attempts = ExamAttempt.objects.filter(exam__in=exams, student=request.user)

        for att in user_attempts:
            if (
                att.exam_id not in attempts_map
                or att.submitted_at > attempts_map[att.exam_id].submitted_at
            ):
                attempts_map[att.exam_id] = att

    # Helper function to format exam item
    def format_exam_item(e):
        att = attempts_map.get(e.id)
        return {
            "exam": e,
            "attempt": att,
            "is_attempted": bool(att),
        }

    exam_items = [format_exam_item(e) for e in exams]
    direct_exam_items = [format_exam_item(e) for e in direct_exams]

    # Structure nested subgroups with their formatted exam items
    formatted_subgroups = []
    for sg_info in subgroups_data:
        formatted_subgroups.append(
            {
                "subgroup": sg_info["subgroup"],
                "exam_items": [format_exam_item(e) for e in sg_info["exams"]],
                "total_questions": sum(e.questions.count() for e in sg_info["exams"]),
                "total_duration": sum(e.duration_minutes for e in sg_info["exams"]),
            }
        )

    og_image_url, og_image_type = get_og_image_data_for_group(request, group, tenant)

    clean_canonical_url = f"{request.scheme}://{request.get_host()}/exams/groups/{urllib.parse.quote(group.slug)}/"

    return render(
        request,
        "courses/frontend/exam_group_detail.html",
        {
            "group": group,
            "exams": exams,
            "direct_exams": direct_exams,
            "direct_exam_items": direct_exam_items,
            "subgroups_data": formatted_subgroups,
            "exam_items": exam_items,
            "is_enrolled": is_enrolled,
            "tenant": tenant,
            "is_privileged": is_privileged,
            "og_image_url": og_image_url,
            "og_image_type": og_image_type,
            "clean_canonical_url": clean_canonical_url,
        },
    )


def exam_group_enroll_view(request, group_slug):
    """



    Handles 1-click free enrollment or paid checkout for an ExamGroup.



    """

    tenant = getattr(request, "tenant", None)

    slug_variants = get_slug_variants(group_slug)

    group_qs = ExamGroup.objects.prefetch_related("exams").filter(
        slug__in=slug_variants
    )

    if tenant:
        group = group_qs.filter(tenant=tenant).first() or group_qs.first()

    else:
        group = group_qs.first()

    if not group:
        cleaned_target = slugify(clean_unquoted_slug(group_slug), allow_unicode=True)

        all_groups = (
            ExamGroup.objects.filter(tenant=tenant)
            if tenant
            else ExamGroup.objects.all()
        )

        for g in all_groups:
            if (
                slugify(g.slug, allow_unicode=True) == cleaned_target
                or slugify(g.title, allow_unicode=True) == cleaned_target
                or bangla_slugify(g.slug) == clean_unquoted_slug(group_slug)
                or bangla_slugify(g.title) == clean_unquoted_slug(group_slug)
            ):
                group = g

                break

    if not group:
        raise Http404("No Exam Group matches the given query.")

    if not request.user.is_authenticated:
        messages.info(
            request,
            "পরীক্ষায় এনরোল করতে অনুগ্রহ করে আগে প্রবেশ (Login) করুন বা নতুন অ্যাকাউন্ট তৈরি করুন।",
        )

        return redirect(f"/login/?next=/exams/groups/{group.slug}/enroll/")

    # If Free Group

    if group.is_free:
        enrollment, _ = ExamGroupEnrollment.objects.get_or_create(
            tenant=tenant,
            user=request.user,
            group=group,
            defaults={
                "is_paid": True,
                "paid_amount": 0.00,
                "payment_method": "Free Enrollment",
            },
        )

        if not enrollment.is_paid:
            enrollment.is_paid = True

            enrollment.save()

        messages.success(
            request,
            f"🎉 অভিনন্দন! '{group.title}' গ্রুপে আপনি সফলভাবে যুক্ত হয়েছেন। এখন সব পরীক্ষা দিতে পারবেন।",
        )

        return redirect(f"/exams/groups/{group.slug}/")
    # If Paid Group
    if request.method == "POST":
        from apps.payments.models import PaymentOrder
        from apps.payments.services import GatewayError, create_gateway_checkout

        order = PaymentOrder.objects.create(
            tenant=tenant,
            user=request.user,
            order_type=PaymentOrder.OrderType.EXAM_GROUP,
            exam_group=group,
            amount=group.effective_price,
            customer_name=request.user.get_full_name(),
            customer_phone=getattr(request.user, "phone_number", "") or "",
            customer_email=request.user.email,
        )
        try:
            invoice = create_gateway_checkout(order)
            order.gateway_reference = invoice.get("reference_id", "")
            order.gateway_checkout_url = invoice.get("checkout_url", "")
            order.save(update_fields=["gateway_reference", "gateway_checkout_url"])
            return redirect(invoice["checkout_url"])
        except GatewayError as exc:
            messages.error(request, f"পেমেন্ট গেটওয়েতে সংযোগ করা যায়নি: {exc!s}")
            return render(
                request, "courses/frontend/exam_group_checkout.html", {"group": group}
            )

    # GET request for paid group: render checkout screen

    return render(
        request,
        "courses/frontend/exam_group_checkout.html",
        {
            "group": group,
            "tenant": tenant,
        },
    )


# =====================================================================


# ⏱️ STUDENT LIVE MCQ EXAM ENGINE & EVALUATION


# =====================================================================


def exam_take_view(request, exam_slug):
    """



    Live real-time MCQ exam taking screen with live countdown timer.



    Also provides a public landing preview for unauthenticated visitors & social crawlers.



    """

    tenant = getattr(request, "tenant", None)

    slug_variants = get_slug_variants(exam_slug)

    exam_qs = Exam.objects.prefetch_related("questions", "groups").filter(
        slug__in=slug_variants
    )

    if tenant:
        exam = exam_qs.filter(tenant=tenant).first() or exam_qs.first()

    else:
        exam = exam_qs.first()

    if not exam:
        cleaned_target = slugify(clean_unquoted_slug(exam_slug), allow_unicode=True)

        all_exams = Exam.objects.filter(tenant=tenant) if tenant else Exam.objects.all()

        for e in all_exams:
            if (
                slugify(e.slug, allow_unicode=True) == cleaned_target
                or slugify(e.title, allow_unicode=True) == cleaned_target
                or bangla_slugify(e.slug) == clean_unquoted_slug(exam_slug)
                or bangla_slugify(e.title) == clean_unquoted_slug(exam_slug)
            ):
                exam = e

                break

    if not exam:
        raise Http404("No Exam matches the given query.")

    # Check publication status:

    # If not published, allow tenant owner, superuser or staff to preview

    is_privileged = False

    if request.user.is_authenticated:
        is_privileged = (
            request.user.is_superuser
            or request.user.is_staff
            or (tenant and getattr(tenant, "owner", None) == request.user)
        )

    if not exam.is_published and not is_privileged:
        raise Http404("এই পরীক্ষাটি বর্তমানে লাইভ নেই।")

    og_image_url, og_image_type = get_og_image_data_for_exam(request, exam, tenant)

    clean_canonical_url = f"{request.scheme}://{request.get_host()}/exams/{urllib.parse.quote(exam.slug)}/"

    questions = exam.questions.all().order_by("order", "id")

    # Check if this exam is part of a paid ExamGroup

    # Direct paid groups or parent groups that are paid
    direct_paid_groups = list(exam.groups.filter(is_free=False, is_published=True))
    parent_paid_groups = []
    for g in exam.groups.filter(is_published=True):
        if g.parent and not g.parent.is_free and g.parent.is_published:
            parent_paid_groups.append(g.parent)

    all_paid_groups = list(
        {g.id: g for g in (direct_paid_groups + parent_paid_groups)}.values()
    )
    paid_group = all_paid_groups[0] if all_paid_groups else None

    # paid_group already computed above

    # If visitor is not logged in, show the Exam Landing / Preview card

    # so social crawlers (WhatsApp, Facebook) can parse OG tags and visitors can see details/pricing

    if not request.user.is_authenticated:
        return render(
            request,
            "courses/frontend/exam_preview.html",
            {
                "exam": exam,
                "questions_count": questions.count(),
                "tenant": tenant,
                "paid_group": paid_group,
                "og_image_url": og_image_url,
                "og_image_type": og_image_type,
                "clean_canonical_url": clean_canonical_url,
            },
        )

    # For authenticated students, check if this exam is restricted to an enrolled paid ExamGroup

    if all_paid_groups and not is_privileged:
        is_enrolled_in_group = ExamGroupEnrollment.objects.filter(
            tenant=tenant, user=request.user, group__in=all_paid_groups, is_paid=True
        ).exists()

        if not is_enrolled_in_group:
            target_group = paid_group

            messages.warning(
                request,
                f"🔒 এই পরীক্ষাটি '{target_group.title}' পেইড মডেল টেস্ট সিরিজের অন্তর্ভুক্ত। অংশ নিতে অনুগ্রহ করে সিরিজটিতে এনরোল করুন।",
            )

            return redirect(f"/exams/groups/{target_group.slug}/")

    if not exam.is_free and not is_privileged:
        from apps.courses.models import ExamEnrollment

        has_single_access = ExamEnrollment.objects.filter(
            tenant=tenant, user=request.user, exam=exam, is_paid=True
        ).exists() or ExamGroupEnrollment.objects.filter(
            tenant=tenant, user=request.user, group__exams=exam, is_paid=True
        ).exists()

        if not has_single_access:
            if request.method == "POST" and request.POST.get("action") == "buy_single_exam":
                ExamEnrollment.objects.update_or_create(
                    tenant=tenant,
                    user=request.user,
                    exam=exam,
                    defaults={
                        "is_paid": True,
                        "paid_amount": exam.price,
                        "payment_method": "Direct Checkout",
                    },
                )
                messages.success(
                    request,
                    f"🎉 '{exam.title}' পরীক্ষায় আপনার এনরোলমেন্ট সফল হয়েছে! এখন পরীক্ষা শুরু করতে পারেন।",
                )
                return redirect(exam.get_absolute_url())

            return render(
                request,
                "courses/frontend/exam_preview.html",
                {
                    "exam": exam,
                    "questions_count": questions.count(),
                    "tenant": tenant,
                    "paid_group": paid_group,
                    "needs_purchase": True,
                    "og_image_url": og_image_url,
                    "og_image_type": og_image_type,
                    "clean_canonical_url": clean_canonical_url,
                },
            )

    if not questions.exists():
        messages.warning(
            request, "এই পরীক্ষায় এখনো কোনো প্রশ্ন যোগ করা হয়নি। অনুগ্রহ করে পরে চেষ্টা করুন।"
        )

        return redirect("dashboard")

        # Schedule check
    if not is_privileged:
        if exam.schedule_status == "upcoming":
            start_str = (
                exam.start_time.strftime("%d %b %Y, %I:%M %p")
                if exam.start_time
                else "নির্ধারিত সময়ে"
            )
            messages.info(
                request, f"⏰ এই পরীক্ষাটি এখনো শুরু হয়নি। পরীক্ষা শুরু হবে: {start_str}।"
            )
            return redirect("dashboard")
        elif exam.schedule_status == "ended":
            messages.error(request, "⌛ এই পরীক্ষার নির্ধারিত সময় সমাপ্ত হয়েছে।")
            return redirect("dashboard")

    # Single attempt enforcement:
    if request.user.is_authenticated and not is_privileged:
        existing_attempts = ExamAttempt.objects.filter(
            exam=exam, student=request.user
        ).order_by("-id")
        max_attempts = getattr(exam, "max_attempts", 1) or 1
        if existing_attempts.count() >= max_attempts:
            latest_attempt = existing_attempts.first()
            messages.info(
                request,
                "আপনি ইতিমধ্যে এই পরীক্ষায় অংশ নিয়েছেন। একজন শিক্ষার্থী একবারই পরীক্ষা দিতে পারবেন। নিচে আপনার ফলাফল দেখুন।",
            )
            return redirect(
                reverse(
                    "courses:exam_result",
                    kwargs={"exam_slug": exam.slug, "attempt_id": latest_attempt.id},
                )
            )

    # Check if student already attempted
    previous_attempt = ExamAttempt.objects.filter(
        exam=exam, student=request.user
    ).first()

    import random as _rnd
    questions_list = list(questions)
    if getattr(exam, "shuffle_questions", False):
        _rnd.shuffle(questions_list)
    if getattr(exam, "shuffle_options", False):
        labels = ["ক", "খ", "গ", "ঘ"]
        for q_obj in questions_list:
            opts = [("A", q_obj.option_a), ("B", q_obj.option_b), ("C", q_obj.option_c), ("D", q_obj.option_d)]
            _rnd.shuffle(opts)
            q_obj.shuffled_options = [(labels[idx], key, val) for idx, (key, val) in enumerate(opts)]

    return render(
        request,
        "courses/frontend/exam_take.html",
        {
            "exam": exam,
            "questions": questions_list,
            "previous_attempt": previous_attempt,
            "tenant": tenant,
            "og_image_url": og_image_url,
            "og_image_type": og_image_type,
            "clean_canonical_url": clean_canonical_url,
        },
    )


@login_required
def exam_submit_view(request, exam_slug):
    """



    Processes MCQ exam answers, computes scores with negative marks,



    creates ExamAttempt record, and syncs to StudentResult.



    """

    if request.method != "POST":
        return redirect(f"/exams/{exam_slug}/")

    tenant = getattr(request, "tenant", None)

    slug_variants = get_slug_variants(exam_slug)

    exam_qs = Exam.objects.prefetch_related("questions").filter(slug__in=slug_variants)

    if tenant:
        exam = exam_qs.filter(tenant=tenant).first() or exam_qs.first()

    else:
        exam = exam_qs.first()

    if not exam:
        cleaned_target = slugify(clean_unquoted_slug(exam_slug), allow_unicode=True)

        all_exams = Exam.objects.filter(tenant=tenant) if tenant else Exam.objects.all()

        for e in all_exams:
            if (
                slugify(e.slug, allow_unicode=True) == cleaned_target
                or slugify(e.title, allow_unicode=True) == cleaned_target
                or bangla_slugify(e.slug) == clean_unquoted_slug(exam_slug)
                or bangla_slugify(e.title) == clean_unquoted_slug(exam_slug)
            ):
                exam = e

                break

    if not exam:
        raise Http404("No Exam matches the given query.")

    is_privileged = (
        request.user.is_superuser
        or request.user.is_staff
        or (tenant and getattr(tenant, "owner", None) == request.user)
    )

    # Schedule status check:
    if not is_privileged:
        if exam.schedule_status == "ended":
            messages.error(
                request,
                "⌛ এই পরীক্ষার নির্ধারিত সময় সমাপ্ত হয়েছে। নতুন করে উত্তরপত্র জমা দেওয়া সম্ভব নয়।",
            )
            return redirect("dashboard")

    # Prevent multiple submissions (Single Attempt Enforcement)
    if request.user.is_authenticated and not is_privileged:
        existing_attempts = ExamAttempt.objects.filter(
            exam=exam, student=request.user
        ).order_by("-id")
        if existing_attempts.count() >= exam.max_attempts:
            latest_attempt = existing_attempts.first()
            messages.warning(
                request,
                "আপনি ইতিমধ্যে এই পরীক্ষায় আপনার উত্তরপত্র জমা দিয়েছেন। একাধিকবার পরীক্ষা দেওয়া অনুমোদিত নয়।",
            )
            return redirect(
                reverse(
                    "courses:exam_result",
                    kwargs={"exam_slug": exam.slug, "attempt_id": latest_attempt.id},
                )
            )

    questions = exam.questions.all()

    answers = {}

    correct_count = 0

    wrong_count = 0

    skipped_count = 0

    total_score = 0.0

    total_marks = 0.0

    time_taken_seconds = int(request.POST.get("time_taken_seconds", 0) or 0)

    for q in questions:
        q_mark = float(q.marks)
        total_marks += q_mark
        user_choice = request.POST.get(f"q_{q.id}", "").strip().upper()
        written_text = request.POST.get(f"written_q_{q.id}", "").strip()
        written_img = request.FILES.get(f"written_file_{q.id}")

        is_written_q = (getattr(q, "question_type", "mcq") == "written") or (
            getattr(exam, "exam_type", "mcq") == "written"
        )
        if is_written_q:
            if written_text or written_img:
                correct_count += 1
                total_score += q_mark
                answers[str(q.id)] = written_text or "[ছবি আপলোড সম্পন্ন]"
            else:
                skipped_count += 1
                answers[str(q.id)] = "[অনুত্তরিত]"
        else:
            answers[str(q.id)] = user_choice
            if not user_choice:
                skipped_count += 1
            elif user_choice == q.correct_option:
                correct_count += 1
                total_score += q_mark
            else:
                wrong_count += 1
                neg = float(exam.negative_mark_per_question)
                total_score -= neg

    total_score = max(0.0, round(total_score, 2))

    percent = (total_score / total_marks * 100) if total_marks > 0 else 0.0

    is_passed = percent >= float(exam.pass_mark)

    # Save ExamAttempt

    attempt = ExamAttempt.objects.create(
        tenant=tenant,
        exam=exam,
        student=request.user,
        score=total_score,
        total_marks=total_marks,
        correct_count=correct_count,
        wrong_count=wrong_count,
        skipped_count=skipped_count,
        is_passed=is_passed,
        answers_json=answers,
        time_taken_seconds=time_taken_seconds,
    )

    # Sync into StudentResult for Student Dashboard Results tab

    grade = (
        "A+"
        if percent >= 80
        else (
            "A"
            if percent >= 70
            else (
                "A-"
                if percent >= 60
                else ("B" if percent >= 50 else ("C" if percent >= 40 else "F"))
            )
        )
    )

    StudentResult.objects.create(
        tenant=tenant,
        student=request.user,
        exam_title=exam.title,
        course_name=exam.course.title if exam.course else "অনলাইন মডেল টেস্ট",
        subject="MCQ পরীক্ষা",
        total_marks=total_marks,
        obtained_marks=total_score,
        grade=grade,
        remarks=f"সঠিক: {correct_count}টি, ভুল: {wrong_count}টি, উত্তরহীন: {skipped_count}টি। ({'পাস' if is_passed else 'ফেল'})",
    )

    messages.success(
        request,
        f"পরীক্ষা সফলভাবে সম্পন্ন হয়েছে! আপনার প্রাপ্ত নম্বর: {total_score}/{total_marks}",
    )

    return redirect(f"/exams/{exam.slug}/result/{attempt.id}/")


@login_required
def exam_result_view(request, exam_slug, attempt_id):
    """



    Scorecard, Performance Analysis, and Question Solution Sheet with Explanations.



    """

    tenant = getattr(request, "tenant", None)

    slug_variants = get_slug_variants(exam_slug)

    exam_qs = Exam.objects.prefetch_related("questions").filter(slug__in=slug_variants)

    if tenant:
        exam = exam_qs.filter(tenant=tenant).first() or exam_qs.first()

    else:
        exam = exam_qs.first()

    if not exam:
        cleaned_target = slugify(clean_unquoted_slug(exam_slug), allow_unicode=True)

        all_exams = Exam.objects.filter(tenant=tenant) if tenant else Exam.objects.all()

        for e in all_exams:
            if (
                slugify(e.slug, allow_unicode=True) == cleaned_target
                or slugify(e.title, allow_unicode=True) == cleaned_target
                or bangla_slugify(e.slug) == clean_unquoted_slug(exam_slug)
                or bangla_slugify(e.title) == clean_unquoted_slug(exam_slug)
            ):
                exam = e

                break

    if not exam:
        raise Http404("No Exam matches the given query.")

    attempt = get_object_or_404(
        ExamAttempt, id=attempt_id, exam=exam, student=request.user
    )

    questions = exam.questions.all().order_by("order", "id")

    student_answers = attempt.answers_json or {}

    # Build detailed question review breakdown

    question_reviews = []

    for q in questions:
        user_choice = student_answers.get(str(q.id), "")

        is_correct = user_choice == q.correct_option

        is_skipped = not bool(user_choice)

        is_wrong = bool(user_choice) and not is_correct

        question_reviews.append(
            {
                "question": q,
                "user_choice": user_choice,
                "is_correct": is_correct,
                "is_skipped": is_skipped,
                "is_wrong": is_wrong,
            }
        )

    merit_list = get_exam_merit_list(exam)

    my_rank = next(
        (
            item
            for item in merit_list
            if item["attempt"].id == attempt.id or item["student"].id == request.user.id
        ),
        None,
    )

    return render(
        request,
        "courses/frontend/exam_result.html",
        {
            "exam": exam,
            "attempt": attempt,
            "question_reviews": question_reviews,
            "tenant": tenant,
            "merit_list": merit_list[:30],
            "total_candidates": len(merit_list),
            "my_rank": my_rank,
        },
    )


# =====================================================================


# 🏆 MCQ MERIT LIST & LEADERBOARD SYSTEM (Ranking & PDF Export)


# =====================================================================


def get_exam_merit_list(exam):
    """



    Computes a sorted merit list for an exam.



    Criteria:



    1. Highest score (-score)



    2. Faster completion time (time_taken_seconds ASC)



    3. Earlier submission timestamp (submitted_at ASC)







    Only the student's best attempt is counted so a single student doesn't duplicate ranks.



    """

    attempts = (
        ExamAttempt.objects.filter(exam=exam)
        .select_related("student")
        .order_by("-score", "time_taken_seconds", "submitted_at")
    )

    student_best_attempts = {}

    for att in attempts:
        std_id = att.student_id

        if std_id not in student_best_attempts:
            student_best_attempts[std_id] = att

    sorted_attempts = sorted(
        student_best_attempts.values(),
        key=lambda x: (-float(x.score), x.time_taken_seconds, x.submitted_at),
    )

    merit_list = []

    for rank, att in enumerate(sorted_attempts, start=1):
        minutes = att.time_taken_seconds // 60

        seconds = att.time_taken_seconds % 60

        time_formatted = (
            f"{to_bengali_numeral(minutes)}মি. {to_bengali_numeral(seconds)}সে."
            if minutes > 0
            else f"{to_bengali_numeral(seconds)} সেকেন্ড"
        )

        rank_bn = to_bengali_numeral(rank)

        badge = (
            "🥇"
            if rank == 1
            else ("🥈" if rank == 2 else ("🥉" if rank == 3 else f"#{rank_bn}"))
        )

        std_name = att.student.get_full_name() or att.student.first_name

        if not std_name or not std_name.strip():
            std_name = att.student.email.split("@")[0]

        institution = getattr(att, "institution_name", "") or ""

        if not institution:
            institution = (
                (att.answers_json or {})
                .get("_student_meta", {})
                .get("institution_name", "")
            )

        if not institution:
            institution = getattr(att.student, "institution_name", "") or ""

        batch = getattr(att, "batch_or_session", "") or ""

        if not batch:
            batch = (
                (att.answers_json or {})
                .get("_student_meta", {})
                .get("batch_or_session", "")
            )

        if not batch:
            hsc = getattr(att.student, "hsc_year", "")

            ssc = getattr(att.student, "ssc_year", "")

            if hsc:
                batch = f"HSC {hsc}"

            elif ssc:
                batch = f"SSC {ssc}"

        merit_list.append(
            {
                "rank": rank,
                "rank_bn": rank_bn,
                "badge": badge,
                "attempt": att,
                "student": att.student,
                "student_name": std_name,
                "institution": institution.strip(),
                "batch": batch.strip(),
                "score": att.score,
                "total_marks": att.total_marks,
                "percentage": att.percentage,
                "correct_count": att.correct_count,
                "wrong_count": att.wrong_count,
                "skipped_count": att.skipped_count,
                "is_passed": att.is_passed,
                "time_taken_seconds": att.time_taken_seconds,
                "time_formatted": time_formatted,
                "submitted_at": att.submitted_at,
            }
        )

    return merit_list


def exam_merit_list_view(request, exam_slug):
    """



    Public / Student Live Merit List & Leaderboard for an exam.



    """

    tenant = getattr(request, "tenant", None)

    slug_variants = get_slug_variants(exam_slug)

    exam_qs = Exam.objects.prefetch_related("questions").filter(slug__in=slug_variants)

    if tenant:
        exam = exam_qs.filter(tenant=tenant).first() or exam_qs.first()

    else:
        exam = exam_qs.first()

    if not exam:
        cleaned_target = slugify(clean_unquoted_slug(exam_slug), allow_unicode=True)

        all_exams = Exam.objects.filter(tenant=tenant) if tenant else Exam.objects.all()

        for e in all_exams:
            if (
                slugify(e.slug, allow_unicode=True) == cleaned_target
                or slugify(e.title, allow_unicode=True) == cleaned_target
                or bangla_slugify(e.slug) == clean_unquoted_slug(exam_slug)
                or bangla_slugify(e.title) == clean_unquoted_slug(exam_slug)
            ):
                exam = e

                break

    if not exam:
        raise Http404("No Exam matches the given query.")

    merit_list = get_exam_merit_list(exam)

    my_rank = None

    if request.user.is_authenticated:
        my_rank = next(
            (item for item in merit_list if item["student"].id == request.user.id),
            None,
        )

    return render(
        request,
        "courses/frontend/exam_merit_list.html",
        {
            "exam": exam,
            "merit_list": merit_list,
            "total_candidates": len(merit_list),
            "my_rank": my_rank,
            "tenant": tenant,
        },
    )


def admin_exam_merit_list_view(request, exam_id):
    """



    Instructor / Tenant Admin detailed Merit List dashboard with analytics and download actions.



    """

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)

    exam = get_object_or_404(Exam.objects.prefetch_related("questions"), id=exam_id)

    merit_list = get_exam_merit_list(exam)

    total_candidates = len(merit_list)

    scores = [float(item["score"]) for item in merit_list]

    highest_score = max(scores) if scores else 0.0

    avg_score = (
        round(sum(scores) / total_candidates, 2) if total_candidates > 0 else 0.0
    )

    passed_count = sum(1 for item in merit_list if item["is_passed"])

    pass_rate = (
        round((passed_count / total_candidates) * 100, 1)
        if total_candidates > 0
        else 0.0
    )

    return render(
        request,
        "courses/backend/exam_merit_list_admin.html",
        {
            "exam": exam,
            "tenant": tenant,
            "merit_list": merit_list,
            "total_candidates": total_candidates,
            "highest_score": highest_score,
            "avg_score": avg_score,
            "passed_count": passed_count,
            "pass_rate": pass_rate,
        },
    )


def admin_exam_merit_list_print_view(request, exam_id):
    """



    Board-Standard, Institutional Printable / PDF Merit List sheet.



    """

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)

    exam = get_object_or_404(Exam.objects.prefetch_related("questions"), id=exam_id)

    merit_list = get_exam_merit_list(exam)

    total_candidates = len(merit_list)

    scores = [float(item["score"]) for item in merit_list]

    highest_score = max(scores) if scores else 0.0

    avg_score = (
        round(sum(scores) / total_candidates, 2) if total_candidates > 0 else 0.0
    )

    passed_count = sum(1 for item in merit_list if item["is_passed"])

    pass_rate = (
        round((passed_count / total_candidates) * 100, 1)
        if total_candidates > 0
        else 0.0
    )

    return render(
        request,
        "courses/backend/exam_merit_list_print.html",
        {
            "exam": exam,
            "tenant": tenant,
            "merit_list": merit_list,
            "total_candidates": total_candidates,
            "highest_score": highest_score,
            "avg_score": avg_score,
            "passed_count": passed_count,
            "pass_rate": pass_rate,
        },
    )


def admin_exam_merit_list_csv_view(request, exam_id):
    """



    Exports full Merit List to CSV for Excel analysis with UTF-8 BOM.



    """

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    import csv

    exam = get_object_or_404(Exam, id=exam_id)

    merit_list = get_exam_merit_list(exam)

    response = HttpResponse(content_type="text/csv; charset=utf-8-sig")

    safe_title = slugify(exam.title, allow_unicode=True) or f"exam_{exam.id}"

    response["Content-Disposition"] = (
        f'attachment; filename="merit_list_{safe_title}.csv"'
    )

    writer = csv.writer(response)

    writer.writerow(
        [
            "মেধা স্থান (Rank)",
            "শিক্ষার্থীর নাম (Student Name)",
            "কলেজ / প্রতিষ্ঠান (College / Institution)",
            "সেশন / ব্যাচ (Session / Batch)",
            "প্রাপ্ত নম্বর (Obtained Score)",
            "মোট নম্বর (Total Marks)",
            "শতকরা হার (Percentage)",
            "সঠিক (Correct)",
            "ভুল (Wrong)",
            "উত্তরহীন (Skipped)",
            "ব্যয়িত সময় (Time Taken)",
            "ফলাফল (Status)",
            "জমা দেওয়ার তারিখ ও সময় (Submitted At)",
        ]
    )

    for item in merit_list:
        writer.writerow(
            [
                item["rank"],
                item["student_name"],
                item["institution"] or "—",
                item["batch"] or "—",
                item["score"],
                item["total_marks"],
                f"{item['percentage']}%",
                item["correct_count"],
                item["wrong_count"],
                item["skipped_count"],
                item["time_formatted"],
                "উত্তীর্ণ" if item["is_passed"] else "অনুত্তীর্ণ",
                item["submitted_at"].strftime("%d/%m/%Y %I:%M %p")
                if item.get("submitted_at")
                else "—",
            ]
        )

    return response


def course_form_page_view(request, course_id=None):
    """Dedicated full-page Course Create / Edit form (replaces modal popup)."""
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)
    batches = AcademyBatch.objects.filter(tenant=tenant, is_active=True).order_by("-created_at")
    course = None
    if course_id:
        course = get_object_or_404(Course, id=course_id, tenant=tenant)

    if request.method == "POST":
        title = request.POST.get("title", "").strip()
        instructor_name = request.POST.get("instructor_name", "").strip()
        batch_id = request.POST.get("batch_id", "").strip()
        batch_obj = AcademyBatch.objects.filter(tenant=tenant, id=int(batch_id)).first() if batch_id.isdigit() else None
        description = request.POST.get("description", "").strip()
        intro_video_url = request.POST.get("intro_video_url", "").strip()
        is_free = request.POST.get("is_free") in ["on", "true", "1"]
        price = 0.00 if is_free else (request.POST.get("price", "0") or "0")
        status = request.POST.get("status", Course.Status.PUBLISHED)

        if not title:
            messages.error(request, "কোর্সের শিরোনাম আবশ্যক।")
        elif course:
            course.title = title
            course.instructor_name = instructor_name
            course.batch = batch_obj
            course.description = description
            course.intro_video_url = intro_video_url
            course.is_free = is_free
            course.price = price
            course.status = status
            if "thumbnail" in request.FILES:
                course.thumbnail = request.FILES["thumbnail"]
            course.save()
            messages.success(request, f"কোর্স '{course.title}' সফলভাবে আপডেট করা হয়েছে!")
            return redirect("/dashboard/?tab=courses")
        else:
            base_slug = slugify(title) or f"course-{int(timezone.now().timestamp())}"
            slug = base_slug
            counter = 1
            while Course.objects.filter(tenant=tenant, slug=slug).exists():
                slug = f"{base_slug}-{counter}"
                counter += 1

            new_course = Course.objects.create(
                tenant=tenant,
                instructor=request.user,
                instructor_name=instructor_name,
                batch=batch_obj,
                title=title,
                slug=slug,
                description=description,
                intro_video_url=intro_video_url,
                price=price,
                is_free=is_free,
                status=status,
            )
            if "thumbnail" in request.FILES:
                new_course.thumbnail = request.FILES["thumbnail"]
                new_course.save(update_fields=["thumbnail"])

            Module.objects.create(
                tenant=tenant,
                course=new_course,
                title="মডিউল ০১: পরিচিতি ও বেসিক শুরু",
                description="কোর্সের প্রাথমিক আলোচনা ও মৌলিক ধারণা",
                order=1,
            )
            messages.success(request, f"কোর্স '{title}' (#{new_course.course_serial}) সফলভাবে তৈরি হয়েছে!")
            return redirect(reverse("courses:course_curriculum", kwargs={"course_id": new_course.id}))

    return render(
        request,
        "courses/backend/course_form.html",
        {
            "tenant": tenant,
            "course": course,
            "batches": batches,
            "active_tab": "courses",
        },
    )


def student_admit_page_view(request):
    """Dedicated page for Coaching Admin to admit/enroll a student with strict tenant isolation."""
    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return redirect(f"/login/?next={request.path}")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)
    batches = AcademyBatch.objects.filter(tenant=tenant, is_active=True).order_by("-created_at")
    courses = Course.objects.filter(tenant=tenant).order_by("-created_at")
    exam_groups = ExamGroup.objects.filter(tenant=tenant, parent__isnull=True).order_by("-created_at")

    if request.method == "POST":
        full_name = request.POST.get("full_name", "").strip()
        phone_or_email = request.POST.get("phone_or_email", "").strip()
        password = request.POST.get("password", "").strip()
        institution_name = request.POST.get("institution_name", "").strip()
        guardian_phone = request.POST.get("guardian_phone", "").strip()
        batch_id = request.POST.get("batch_id", "").strip()
        course_id = request.POST.get("course_id", "").strip()
        exam_group_id = request.POST.get("exam_group_id", "").strip()

        if not full_name or not phone_or_email:
            messages.error(request, "শিক্ষার্থীর নাম এবং মোবাইল নম্বর বা ইমেইল প্রদান করুন।")
        else:
            User = get_user_model()
            cleaned = re.sub(r"\s+", "", phone_or_email)
            is_phone = cleaned.isdigit() or (cleaned.startswith("+") and cleaned[1:].isdigit())
            phone_digits = re.sub(r"\D", "", cleaned) if is_phone else ""
            email = f"{phone_digits}@student.academy" if is_phone else cleaned.lower()

            student_user = (
                User.objects.filter(email=email).first()
                or (User.objects.filter(phone_number=phone_digits).first() if phone_digits else None)
            )
            if not student_user:
                name_parts = full_name.split(" ", 1)
                student_user = User.objects.create_user(
                    email=email,
                    password=password if len(password) >= 6 else (phone_digits or "123456"),
                    first_name=name_parts[0],
                    last_name=name_parts[1] if len(name_parts) > 1 else "",
                    phone_number=phone_digits,
                    institution_name=institution_name,
                    guardian_phone=guardian_phone,
                )
            else:
                updated_fields = []
                if full_name and not student_user.first_name:
                    name_parts = full_name.split(" ", 1)
                    student_user.first_name = name_parts[0]
                    student_user.last_name = name_parts[1] if len(name_parts) > 1 else ""
                    updated_fields.extend(["first_name", "last_name"])
                if institution_name and not student_user.institution_name:
                    student_user.institution_name = institution_name
                    updated_fields.append("institution_name")
                if guardian_phone and not student_user.guardian_phone:
                    student_user.guardian_phone = guardian_phone
                    updated_fields.append("guardian_phone")
                if updated_fields:
                    student_user.save(update_fields=updated_fields)

            batch_obj = AcademyBatch.objects.filter(tenant=tenant, id=int(batch_id)).first() if batch_id.isdigit() else None
            mem, _ = TenantMembership.objects.unscoped().get_or_create(
                tenant=tenant,
                user=student_user,
                defaults={"role": TenantMembership.Role.STUDENT, "is_active": True, "batch": batch_obj},
            )
            if batch_obj and mem.batch_id != batch_obj.id:
                mem.batch = batch_obj
                mem.save(update_fields=["batch"])
            if not mem.is_active:
                mem.is_active = True
                mem.save(update_fields=["is_active"])

            enrolled_notes = []
            if course_id and course_id.isdigit():
                course_obj = Course.objects.filter(tenant=tenant, id=int(course_id)).first()
                if course_obj:
                    Enrollment.objects.get_or_create(
                        tenant=tenant,
                        user=student_user,
                        course=course_obj,
                        defaults={"status": Enrollment.Status.ACTIVE},
                    )
                    enrolled_notes.append(f"কোর্স: {course_obj.title}")

            if exam_group_id and exam_group_id.isdigit():
                group_obj = ExamGroup.objects.filter(tenant=tenant, id=int(exam_group_id)).first()
                if group_obj:
                    ExamGroupEnrollment.objects.get_or_create(
                        tenant=tenant,
                        student=student_user,
                        group=group_obj,
                        defaults={"is_active": True},
                    )
                    enrolled_notes.append(f"MCQ গ্রুপ: {group_obj.title}")

            extra = f" ({', '.join(enrolled_notes)})" if enrolled_notes else ""
            messages.success(
                request,
                f"শিক্ষার্থী '{full_name}' (সিরিয়াল #{mem.student_serial}) সফলভাবে ভর্তি হয়েছেন{extra}!",
            )
            return redirect("/dashboard/?tab=students")

    return render(
        request,
        "courses/backend/student_admit.html",
        {
            "tenant": tenant,
            "batches": batches,
            "courses": courses,
            "exam_groups": exam_groups,
            "active_tab": "students",
        },
    )


def _build_tenant_ai_reply(tenant, question: str) -> str:
    """Generates a strictly tenant-isolated AI/Chatbot response using only this academy's data."""
    q = (question or "").lower()
    name = tenant.name if tenant else "একাডেমি"
    branding = (tenant.branding or {}) if tenant else {}

    courses = list(
        Course.objects.filter(tenant=tenant, status=Course.Status.PUBLISHED).order_by("-created_at")[:6]
    )
    groups = list(
        ExamGroup.objects.filter(tenant=tenant, is_published=True, parent__isnull=True).order_by("-created_at")[:6]
    )
    books = list(Book.objects.filter(tenant=tenant).order_by("-is_featured", "-created_at")[:5])

    phone = branding.get("contact_phone") or branding.get("whatsapp_number") or ""
    address = branding.get("contact_address") or ""

    if any(k in q for k in ["কোর্স", "course", "ভর্তি", "ব্যাচ", "ফি", "price", "টাকা", "কত"]):
        if courses:
            lines = [
                f"• {c.title} — {'সম্পূর্ণ ফ্রি' if c.is_free else f'৳{c.price}'}"
                for c in courses
            ]
            return (
                f"[লাইভ সহায়ক] {name}-এর চলমান কোর্সসমূহ:\n"
                + "\n".join(lines)
                + "\n\nযেকোনো কোর্সে ভর্তি হতে 'প্রিমিয়াম' বা 'কোর্সসমূহ' পেজ থেকে বিস্তারিত দেখুন। আমাদের এডমিন টিম শীঘ্রই আপনাকে সরাসরি উত্তর দেবেন।"
            )
        return f"[লাইভ সহায়ক] {name}-এ নতুন কোর্স শীঘ্রই যুক্ত হচ্ছে। বিস্তারিত জানতে {phone or 'এডমিনের সাথে'} যোগাযোগ করুন।"

    if any(k in q for k in ["পরীক্ষা", "mcq", "মডেল", "exam", "টেস্ট", "রুটিন"]):
        if groups:
            lines = [
                f"• {g.title} ({'ফ্রি' if g.is_free else f'৳{g.effective_price}'})"
                for g in groups
            ]
            return (
                f"[লাইভ সহায়ক] {name}-এর সক্রিয় MCQ ও মডেল টেস্টসমূহ:\n"
                + "\n".join(lines)
                + "\n\nআপনার ড্যাশবোর্ডের 'পরীক্ষা' বা 'মডেল টেস্ট' ট্যাব থেকে সরাসরি পরীক্ষায় অংশ নিতে পারবেন।"
            )
        return f"[লাইভ সহায়ক] {name}-এর পরীক্ষা সংক্রান্ত তথ্য ড্যাশবোর্ডের 'পরীক্ষা' ট্যাবে পাবেন।"

    if any(k in q for k in ["বই", "book", "নোট", "পিডিএফ", "pdf", "লেকচার"]):
        if books:
            lines = [f"• {b.title} (৳{b.price})" for b in books]
            return f"[লাইভ সহায়ক] {name}-এর প্রকাশিত বইসমূহ:\n" + "\n".join(lines)
        return f"[লাইভ সহায়ক] {name}-এর বই ও ফ্রি নোটস ওয়েবসাইটের 'বইসমূহ' ও 'ফ্রি রিসোর্স' সেকশনে পাবেন।"

    if any(k in q for k in ["যোগাযোগ", "নাম্বার", "ফোন", "whatsapp", "ঠিকানা", "কোথায়", "contact", "number"]):
        parts = [f"[লাইভ সহায়ক] {name}-এর সাথে যোগাযোগের তথ্য:"]
        if phone:
            parts.append(f"• হেল্পলাইন / WhatsApp: {phone}")
        if address:
            parts.append(f"• ঠিকানা: {address}")
        if not phone and not address:
            parts.append("• আপনার বার্তাটি এডমিনের কাছে পাঠানো হয়েছে, শীঘ্রই উত্তর পাবেন।")
        return "\n".join(parts)

    summary_parts = [f"[লাইভ সহায়ক] আসসালামু আলাইকুম! {name}-এ আপনাকে স্বাগতম।"]
    if courses:
        summary_parts.append(f"আমাদের {len(courses)}+ টি কোর্স ও {len(groups)}টি মডেল টেস্ট সিরিজ চালু আছে।")
    if phone:
        summary_parts.append(f"জরুরি প্রয়োজনে কল/WhatsApp করুন: {phone}।")
    summary_parts.append("আপনার প্রশ্নটি সংরক্ষিত হয়েছে — আমাদের একাডেমি এডমিন অনলাইনে এলে সরাসরি উত্তর দেবেন।")
    return " ".join(summary_parts)


def ai_support_chat_api(request):
    """Student/Visitor -> Academy Live Chat API (100% tenant-isolated)."""
    if request.method != "POST":
        return JsonResponse({"error": "POST required"}, status=405)

    tenant = getattr(request, "tenant", None)
    if not tenant:
        return JsonResponse({"error": "Academy context required"}, status=400)

    body_data = {}
    if request.body:
        try:
            import json as _json
            body_data = _json.loads(request.body.decode("utf-8"))
        except Exception:
            body_data = {}

    msg_text = (request.POST.get("message") or body_data.get("message") or "").strip()
    guest_name = (request.POST.get("guest_name") or body_data.get("guest_name") or "").strip()
    guest_phone = (request.POST.get("guest_phone") or body_data.get("guest_phone") or "").strip()
    init_only = bool(body_data.get("init_only") or request.POST.get("init_only"))
    is_callback_lead = bool(body_data.get("callback_lead") or request.POST.get("callback_lead"))

    if is_callback_lead:
        lead_name = (body_data.get("student_name") or guest_name or "").strip()
        lead_phone = (body_data.get("student_phone") or guest_phone or "").strip()
        unanswered_q = (body_data.get("unanswered_question") or msg_text or "").strip()
        if not lead_phone or len(re.sub(r"\D", "", lead_phone)) < 6:
            return JsonResponse({"ok": False, "error": "সঠিক মোবাইল নম্বর দিন।"}, status=400)
        ChatbotLead.objects.create(
            tenant=tenant,
            student_name=lead_name,
            student_phone=lead_phone,
            unanswered_question=unanswered_q,
        )
        return JsonResponse(
            {
                "ok": True,
                "lead_saved": True,
                "message": "ধন্যবাদ! আপনার নাম ও মোবাইল নম্বর সংরক্ষণ করা হয়েছে। আমাদের একাডেমি টিম শীঘ্রই আপনার সাথে যোগাযোগ করবে।",
            }
        )

    chat_user = request.user if request.user.is_authenticated else None
    if not chat_user:
        User = get_user_model()
        guest_uid = request.session.get(f"livechat_guest_user_id_{tenant.id}")
        if guest_uid:
            chat_user = User.objects.filter(id=guest_uid).first()

        if not chat_user:
            phone_digits = re.sub(r"\D", "", guest_phone)
            if not guest_name or len(phone_digits) < 6:
                return JsonResponse(
                    {
                        "ok": False,
                        "require_identity": True,
                        "error": "চ্যাট শুরু করতে আপনার নাম এবং সঠিক মোবাইল নম্বর দিন।",
                    },
                    status=400,
                )
            email = f"{phone_digits}@student.academy"
            chat_user = (
                User.objects.filter(email=email).first()
                or User.objects.filter(phone_number=phone_digits).first()
            )
            if not chat_user:
                chat_user = User.objects.create_user(
                    email=email,
                    password=None,
                    first_name=guest_name,
                    phone_number=phone_digits,
                )
            elif not chat_user.first_name:
                chat_user.first_name = guest_name
                chat_user.save(update_fields=["first_name"])

            TenantMembership.objects.unscoped().get_or_create(
                tenant=tenant,
                user=chat_user,
                defaults={"role": TenantMembership.Role.STUDENT, "is_active": True},
            )
            request.session[f"livechat_guest_user_id_{tenant.id}"] = chat_user.id

    thread, _ = SupportThread.objects.get_or_create(
        tenant=tenant,
        student=chat_user,
        defaults={
            "subject": f"{tenant.name} লাইভ চ্যাট",
            "category": "একাডেমি সাপোর্ট",
            "status": SupportThread.Status.OPEN,
        },
    )

    if init_only:
        existing_msgs = [
            {
                "id": m.id,
                "message": m.message,
                "is_staff_reply": m.is_staff_reply,
                "created_at": timezone.localtime(m.created_at).strftime("%d %b, %I:%M %p"),
            }
            for m in thread.messages.order_by("id")
        ]
        return JsonResponse(
            {
                "ok": True,
                "identity_saved": True,
                "guest_name": chat_user.first_name or chat_user.email,
                "messages": existing_msgs,
            }
        )

    if not msg_text:
        return JsonResponse({"error": "বার্তা লিখুন।"}, status=400)

    student_msg = SupportChatMessage.objects.create(
        tenant=tenant,
        thread=thread,
        sender=chat_user,
        message=msg_text,
        is_staff_reply=False,
    )

    # Check if a human admin replied in the last 5 minutes; if not, auto-reply
    five_min_ago = timezone.now() - timedelta(minutes=5)
    recent_human_admin_reply = (
        thread.messages.filter(is_staff_reply=True, created_at__gte=five_min_ago)
        .exclude(message__startswith="[AI সহায়ক]")
        .exclude(message__startswith="[লাইভ সহায়ক]")
        .exists()
    )

    ai_reply_data = None
    show_callback_form = False
    if not recent_human_admin_reply:
        from apps.courses.chatbot_service import generate_chatbot_reply

        # Auto-capture phone number if student replies with a phone number after an unanswered question
        phone_match = re.search(r"(?:\+?88)?01[3-9]\d{8}", re.sub(r"[\s\-]", "", msg_text))
        if phone_match:
            last_bot_msg = thread.messages.filter(is_staff_reply=True).order_by("-id").first()
            if last_bot_msg and ("সুনির্দিষ্ট উত্তর" in last_bot_msg.message or "do not have that" in last_bot_msg.message.lower()):
                prev_q = thread.messages.filter(is_staff_reply=False, id__lt=student_msg.id).order_by("-id").first()
                ChatbotLead.objects.create(
                    tenant=tenant,
                    student_name=chat_user.first_name or "",
                    student_phone=phone_match.group(0),
                    unanswered_question=prev_q.message if prev_q else msg_text,
                )
                ai_text = "ধন্যবাদ! আপনার মোবাইল নম্বরটি সংরক্ষণ করা হয়েছে। আমাদের টিম শীঘ্রই আপনাকে কল বা মেসেজ করবে।"
                is_answered = True
            else:
                ai_text, is_answered = generate_chatbot_reply(tenant, msg_text)
        else:
            ai_text, is_answered = generate_chatbot_reply(tenant, msg_text)

        show_callback_form = not is_answered
        if not is_answered:
            request.session[f"last_unanswered_q_{tenant.id}"] = msg_text

        ai_sender = tenant.owner or chat_user
        ai_msg = SupportChatMessage.objects.create(
            tenant=tenant,
            thread=thread,
            sender=ai_sender,
            message=ai_text,
            is_staff_reply=True,
        )
        ai_reply_data = {
            "id": ai_msg.id,
            "message": ai_msg.message,
            "is_staff_reply": True,
            "created_at": timezone.localtime(ai_msg.created_at).strftime("%d %b, %I:%M %p"),
        }

    thread.save(update_fields=["updated_at"])

    return JsonResponse(
        {
            "ok": True,
            "is_guest": not request.user.is_authenticated,
            "show_callback_form": show_callback_form,
            "student_message": {
                "id": student_msg.id,
                "message": student_msg.message,
                "is_staff_reply": False,
                "created_at": timezone.localtime(student_msg.created_at).strftime("%d %b, %I:%M %p"),
            },
            "ai_reply": ai_reply_data,
        }
    )


def live_chat_poll_api(request):
    """Real-time polling endpoint for student live chat and admin support inbox."""
    tenant = getattr(request, "tenant", None)
    if not tenant:
        return JsonResponse({"ok": True, "messages": []})

    try:
        after_id = int(request.GET.get("after_id", 0) or 0)
    except ValueError:
        after_id = 0

    thread_id = request.GET.get("thread_id")
    if thread_id:
        if not request.user.is_authenticated:
            return JsonResponse({"ok": False, "messages": []}, status=403)
        is_staff = (
            request.user.is_superuser
            or tenant.owner_id == request.user.id
            or TenantMembership.objects.unscoped().filter(
                tenant=tenant,
                user=request.user,
                role__in=[
                    TenantMembership.Role.ADMIN,
                    TenantMembership.Role.INSTRUCTOR,
                    TenantMembership.Role.MODERATOR,
                ],
                is_active=True,
            ).exists()
        )
        if not is_staff:
            return JsonResponse({"ok": False, "messages": []}, status=403)
        thread = SupportThread.objects.filter(tenant=tenant, id=thread_id).first()
    elif request.user.is_authenticated:
        thread = SupportThread.objects.filter(tenant=tenant, student=request.user).first()
    else:
        guest_uid = request.session.get(f"livechat_guest_user_id_{tenant.id}")
        thread = (
            SupportThread.objects.filter(tenant=tenant, student_id=guest_uid).first()
            if guest_uid
            else None
        )

    if not thread:
        return JsonResponse({"ok": True, "messages": []})

    qs = thread.messages.filter(id__gt=after_id).order_by("id")
    msgs = [
        {
            "id": m.id,
            "message": m.message,
            "is_staff_reply": m.is_staff_reply,
            "created_at": timezone.localtime(m.created_at).strftime("%d %b, %I:%M %p"),
        }
        for m in qs
    ]
    return JsonResponse({"ok": True, "thread_id": thread.id, "messages": msgs})


def _get_active_admin_session(request, tenant):
    if not tenant or not hasattr(request, "session"):
        return ""
    return (request.session.get(f"admin_active_session_{tenant.id}", "") or "").strip()


def _filter_qs_by_session(
    qs,
    session_val,
    has_batch=True,
    date_field="created_at",
    course_batch_relation=None,
):
    """Filter a queryset globally by the header-selected academy session/year."""
    if not session_val:
        return qs
    is_year = session_val.isdigit() and len(session_val) == 4
    if has_batch:
        cond = Q(batch__session=session_val)
        if is_year:
            cond = cond | Q(batch__session__startswith=session_val) | Q(
                batch__isnull=True, **{f"{date_field}__year": int(session_val)}
            )
        return qs.filter(cond)
    if course_batch_relation:
        cond = Q(**{f"{course_batch_relation}__session": session_val})
        if is_year:
            cond = cond | Q(
                **{f"{course_batch_relation}__session__startswith": session_val}
            ) | Q(
                **{
                    f"{course_batch_relation}__isnull": True,
                    f"{date_field}__year": int(session_val),
                }
            )
        return qs.filter(cond)
    if is_year:
        return qs.filter(**{f"{date_field}__year": int(session_val)})
    return qs


@login_required
def set_admin_session_view(request):
    """Globally switches the active session/year for the coaching admin studio."""
    tenant = getattr(request, "tenant", None)
    if tenant and request.method == "POST":
        session_val = (request.POST.get("session") or "").strip()
        key = f"admin_active_session_{tenant.id}"
        if session_val:
            request.session[key] = session_val
        else:
            request.session.pop(key, None)
    next_url = (
        request.POST.get("next")
        or request.GET.get("next")
        or request.META.get("HTTP_REFERER")
        or "/dashboard/"
    )
    return redirect(next_url)


def _get_master_bank_meta():
    """Return cached category counts and subject lists for the Master Question Bank."""
    from django.core.cache import cache

    ver = cache.get("master_mcq_bank_version", 1)
    cache_key = f"master_mcq_meta_v{ver}"
    meta = cache.get(cache_key)
    if meta is not None:
        return meta

    categories = list(
        MCQCategory.objects.filter(is_active=True)
        .annotate(mcq_count=Count("master_mcqs"))
        .order_by("order", "name")
        .values("id", "name", "slug", "mcq_count")
    )
    subjects = list(
        MasterMCQ.objects.values_list("subject", flat=True)
        .distinct()
        .order_by("subject")
    )
    total_count = MasterMCQ.objects.count()
    meta = {
        "categories": categories,
        "subjects": [s for s in subjects if s],
        "total_count": total_count,
    }
    cache.set(cache_key, meta, 900)
    return meta


def _filter_master_mcqs_cached(category_id="", subject="", topic="", difficulty="", q="", page=1, per_page=25):
    """Filter MasterMCQ with versioned Redis/Django cache for fast pagination."""
    from django.core.cache import cache
    from django.core.paginator import Paginator
    import hashlib

    ver = cache.get("master_mcq_bank_version", 1)
    raw_key = f"v{ver}|{category_id}|{subject}|{topic}|{difficulty}|{q}|{page}|{per_page}"
    cache_key = "master_mcq_filter_" + hashlib.md5(raw_key.encode("utf-8")).hexdigest()
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    qs = MasterMCQ.objects.select_related("category").all()
    if category_id:
        qs = qs.filter(category_id=category_id)
    if subject:
        qs = qs.filter(subject__iexact=subject)
    if topic:
        qs = qs.filter(topic__icontains=topic)
    if difficulty:
        qs = qs.filter(difficulty=difficulty)
    if q:
        qs = qs.filter(
            Q(question_text__icontains=q)
            | Q(topic__icontains=q)
            | Q(subject__icontains=q)
        )

    paginator = Paginator(qs.order_by("-id"), per_page)
    page_obj = paginator.get_page(page)
    result = {
        "items": list(page_obj.object_list),
        "total": paginator.count,
        "num_pages": paginator.num_pages,
        "page": page_obj.number,
        "has_next": page_obj.has_next(),
        "has_prev": page_obj.has_previous(),
        "next_page": page_obj.next_page_number() if page_obj.has_next() else None,
        "prev_page": page_obj.previous_page_number() if page_obj.has_previous() else None,
    }
    cache.set(cache_key, result, 600)
    return result


@login_required
def master_bank_hub_view(request):
    """Coaching Admin Master Question Bank browser & exam selector from sidebar."""
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)
    exams = Exam.objects.filter(tenant=tenant).order_by("-id")
    meta = _get_master_bank_meta()
    bank_data = _filter_master_mcqs_cached(page=1)
    used_master_ids = set(
        ExamQuestion.objects.filter(tenant=tenant, source_master_id__isnull=False)
        .values_list("source_master_id", flat=True)
    )

    return render(
        request,
        "courses/backend/exam_master_bank.html",
        {
            "exam": None,
            "tenant_exams": exams,
            "tenant": tenant,
            "categories": meta["categories"],
            "subjects": meta["subjects"],
            "total_master_count": meta["total_count"],
            "bank": bank_data,
            "used_master_ids": used_master_ids,
            "exam_question_count": 0,
        },
    )


@login_required
def exam_master_bank_view(request, exam_id):
    """Coaching Admin page to browse, filter, manually pick, or auto-generate MCQs from MasterMCQ."""
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)
    exam = get_object_or_404(Exam, id=exam_id, tenant=tenant)
    meta = _get_master_bank_meta()
    bank_data = _filter_master_mcqs_cached(page=1)
    used_master_ids = set(
        ExamQuestion.objects.filter(tenant=tenant, source_master_id__isnull=False)
        .values_list("source_master_id", flat=True)
    )

    return render(
        request,
        "courses/backend/exam_master_bank.html",
        {
            "exam": exam,
            "tenant": tenant,
            "categories": meta["categories"],
            "subjects": meta["subjects"],
            "total_master_count": meta["total_count"],
            "bank": bank_data,
            "used_master_ids": used_master_ids,
            "exam_question_count": exam.questions.count(),
        },
    )


@login_required
def exam_master_bank_filter_htmx(request, exam_id=None):
    """HTMX partial returning filtered & paginated MasterMCQ rows."""
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)
    exam = get_object_or_404(Exam, id=exam_id, tenant=tenant) if exam_id else None

    category_id = request.GET.get("category", "").strip()
    subject = request.GET.get("subject", "").strip()
    topic = request.GET.get("topic", "").strip()
    difficulty = request.GET.get("difficulty", "").strip()
    q = request.GET.get("q", "").strip()
    try:
        page = int(request.GET.get("page", 1) or 1)
    except ValueError:
        page = 1

    bank_data = _filter_master_mcqs_cached(
        category_id=category_id,
        subject=subject,
        topic=topic,
        difficulty=difficulty,
        q=q,
        page=page,
    )
    used_master_ids = set(
        ExamQuestion.objects.filter(tenant=tenant, source_master_id__isnull=False)
        .values_list("source_master_id", flat=True)
    )

    return render(
        request,
        "courses/backend/partials/master_bank_table.html",
        {
            "exam": exam,
            "bank": bank_data,
            "used_master_ids": used_master_ids,
            "filters": {
                "category": category_id,
                "subject": subject,
                "topic": topic,
                "difficulty": difficulty,
                "q": q,
            },
        },
    )


def _copy_master_mcqs_to_exam(tenant, exam, master_mcqs):
    """Copy MasterMCQ rows into tenant-isolated ExamQuestion rows."""
    last_q = exam.questions.order_by("-order").first()
    next_order = (last_q.order if last_q else 0) + 1
    new_rows = []
    for m in master_mcqs:
        new_rows.append(
            ExamQuestion(
                tenant=tenant,
                exam=exam,
                question_type="mcq",
                question_text=m.question_text,
                option_a=m.option_a,
                option_b=m.option_b,
                option_c=m.option_c,
                option_d=m.option_d,
                correct_option=m.correct_option,
                explanation=m.explanation,
                marks=1.00,
                order=next_order,
                source_master_id=m.id,
            )
        )
        next_order += 1
    if new_rows:
        ExamQuestion.objects.bulk_create(new_rows)
    return len(new_rows)


@login_required
def exam_master_bank_import_selected_htmx(request, exam_id):
    """HTMX endpoint to copy checked MasterMCQ items into this tenant's Exam."""
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    tenant = getattr(request, "tenant", None)
    exam = get_object_or_404(Exam, id=exam_id, tenant=tenant)
    selected_ids = request.POST.getlist("master_ids")
    clean_ids = [int(x) for x in selected_ids if str(x).isdigit()]

    if not clean_ids:
        return HttpResponse(
            '<div class="p-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-xs font-semibold">'
            "অনুগ্রহ করে অন্তত একটি প্রশ্ন সিলেক্ট করুন।"
            "</div>"
        )

    master_qs = list(MasterMCQ.objects.filter(id__in=clean_ids))
    added_count = _copy_master_mcqs_to_exam(tenant, exam, master_qs)
    total_q = exam.questions.count()

    return HttpResponse(
        f'<div class="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-semibold flex items-center justify-between">'
        f'<span>সফলভাবে {added_count}টি প্রশ্ন আপনার পরীক্ষায় কপি করা হয়েছে (মোট প্রশ্ন: {total_q}টি)।</span>'
        f'<a href="/courses/manage/exams/{exam.id}/builder/" class="underline font-bold">বিল্ডারে ফিরে যান →</a>'
        f"</div>"
        f'<span id="exam-q-count-badge" hx-swap-oob="true">{total_q}</span>'
    )


@login_required
def exam_master_bank_auto_generate_htmx(request, exam_id):
    """HTMX endpoint to randomly auto-generate Easy/Medium/Hard MCQs from MasterMCQ."""
    if request.method != "POST":
        return HttpResponseForbidden("POST required.")
    if not _check_tenant_admin(request):
        return HttpResponseForbidden("Admin or Instructor permission required.")

    import random

    tenant = getattr(request, "tenant", None)
    exam = get_object_or_404(Exam, id=exam_id, tenant=tenant)

    category_id = request.POST.get("category", "").strip()
    subject = request.POST.get("subject", "").strip()
    avoid_duplicates = request.POST.get("avoid_duplicates") in ["on", "true", "1"]

    def _to_int(val):
        try:
            return max(0, min(200, int(val or 0)))
        except ValueError:
            return 0

    easy_n = _to_int(request.POST.get("easy_count"))
    med_n = _to_int(request.POST.get("medium_count"))
    hard_n = _to_int(request.POST.get("hard_count"))

    if easy_n + med_n + hard_n == 0:
        return HttpResponse(
            '<div class="p-3 rounded-lg bg-amber-50 border border-amber-200 text-amber-800 text-xs font-semibold">'
            "Easy, Medium অথবা Hard প্রশ্নের সংখ্যা উল্লেখ করুন।"
            "</div>"
        )

    base_qs = MasterMCQ.objects.all()
    if category_id:
        base_qs = base_qs.filter(category_id=category_id)
    if subject:
        base_qs = base_qs.filter(subject__iexact=subject)
    if avoid_duplicates:
        used_ids = ExamQuestion.objects.filter(
            tenant=tenant, source_master_id__isnull=False
        ).values_list("source_master_id", flat=True)
        base_qs = base_qs.exclude(id__in=used_ids)

    picked = []
    for diff_label, want_n in [("Easy", easy_n), ("Medium", med_n), ("Hard", hard_n)]:
        if want_n <= 0:
            continue
        pool = list(base_qs.filter(difficulty=diff_label))
        if len(pool) > want_n:
            picked.extend(random.sample(pool, want_n))
        else:
            picked.extend(pool)

    added_count = _copy_master_mcqs_to_exam(tenant, exam, picked)
    total_q = exam.questions.count()

    if added_count == 0:
        return HttpResponse(
            '<div class="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-800 text-xs font-semibold">'
            "নির্বাচিত ফিল্টারে নতুন কোনো প্রশ্ন পাওয়া যায়নি (Avoid Duplicates চালু থাকলে তা বাদ দেয়া হয়েছে)।"
            "</div>"
        )

    return HttpResponse(
        f'<div class="p-3 rounded-lg bg-emerald-50 border border-emerald-200 text-emerald-800 text-xs font-semibold flex items-center justify-between">'
        f'<span>অটো-জেনারেট সম্পন্ন! {added_count}টি প্রশ্ন পরীক্ষায় যুক্ত হয়েছে (মোট প্রশ্ন: {total_q}টি)।</span>'
        f'<a href="/courses/manage/exams/{exam.id}/builder/" class="underline font-bold">কাস্টমাইজ ও পাবলিশ করুন →</a>'
        f"</div>"
        f'<span id="exam-q-count-badge" hx-swap-oob="true">{total_q}</span>'
    )


@login_required
def superadmin_master_mcq_import_view(request):
    """Super Admin bulk JSON/CSV uploader for 2,000-3,000+ global MasterMCQs."""
    if not request.user.is_superuser:
        return HttpResponseForbidden("Super Admin permission required.")

    import csv
    import io
    import json as _json
    from django.utils.text import slugify

    categories = MCQCategory.objects.annotate(mcq_count=Count("master_mcqs")).order_by("order", "name")
    total_master = MasterMCQ.objects.count()

    if request.method == "POST":
        upload_file = request.FILES.get("file")
        raw_json = request.POST.get("raw_json", "").strip()
        default_cat_id = request.POST.get("default_category_id", "").strip()

        rows = []
        try:
            if upload_file:
                fname = upload_file.name.lower()
                text_data = upload_file.read().decode("utf-8-sig")
                if fname.endswith(".json"):
                    rows = _json.loads(text_data)
                elif fname.endswith(".csv"):
                    reader = csv.DictReader(io.StringIO(text_data))
                    rows = list(reader)
                else:
                    messages.error(request, "শুধুমাত্র .json অথবা .csv ফাইল আপলোড করুন।")
                    return redirect("courses:superadmin_master_mcq_import")
            elif raw_json:
                rows = _json.loads(raw_json)
        except Exception as exc:
            messages.error(request, f"ফাইল/JSON পার্স করতে সমস্যা হয়েছে: {exc}")
            return redirect("courses:superadmin_master_mcq_import")

        if not isinstance(rows, list) or not rows:
            messages.error(request, "কোনো বৈধ MCQ ডেটা পাওয়া যায়নি।")
            return redirect("courses:superadmin_master_mcq_import")

        cat_by_slug = {c.slug: c for c in MCQCategory.objects.all()}
        cat_by_name = {c.name.lower(): c for c in MCQCategory.objects.all()}
        default_cat = MCQCategory.objects.filter(id=default_cat_id).first() if default_cat_id else None

        existing_pairs = set(MasterMCQ.objects.values_list("category_id", "question_text"))
        to_create = []
        skipped = 0

        for item in rows:
            cat_val = (item.get("category") or item.get("category_slug") or "").strip()
            cat = cat_by_slug.get(cat_val) or cat_by_name.get(cat_val.lower()) or default_cat
            if not cat and cat_val:
                s = slugify(cat_val) or "general"
                cat, _ = MCQCategory.objects.get_or_create(slug=s, defaults={"name": cat_val})
                cat_by_slug[cat.slug] = cat
                cat_by_name[cat.name.lower()] = cat
            if not cat:
                skipped += 1
                continue

            q_text = (item.get("question_text") or "").strip()
            if not q_text or (cat.id, q_text) in existing_pairs:
                skipped += 1
                continue

            existing_pairs.add((cat.id, q_text))
            diff = (item.get("difficulty") or "Medium").strip().title()
            if diff not in ("Easy", "Medium", "Hard"):
                diff = "Medium"
            corr = (item.get("correct_option") or "A").strip().upper()[:1]
            if corr not in ("A", "B", "C", "D"):
                corr = "A"

            to_create.append(
                MasterMCQ(
                    category=cat,
                    subject=(item.get("subject") or "General").strip()[:120],
                    topic=(item.get("topic") or "").strip()[:160],
                    question_text=q_text,
                    option_a=(item.get("option_a") or "").strip()[:500],
                    option_b=(item.get("option_b") or "").strip()[:500],
                    option_c=(item.get("option_c") or "").strip()[:500],
                    option_d=(item.get("option_d") or "").strip()[:500],
                    correct_option=corr,
                    explanation=(item.get("explanation") or "").strip(),
                    difficulty=diff,
                )
            )

        if to_create:
            MasterMCQ.objects.bulk_create(to_create, batch_size=500)
            MasterMCQ.bump_cache_version()

        messages.success(
            request,
            f"সফলভাবে {len(to_create)}টি নতুন Master MCQ যুক্ত হয়েছে! ({skipped}টি ডুপ্লিকেট/অবৈধ বাদ দেওয়া হয়েছে)",
        )
        return redirect("courses:superadmin_master_mcq_import")

    return render(
        request,
        "courses/backend/superadmin_master_mcq_import.html",
        {
            "categories": categories,
            "total_master": total_master,
        },
    )
