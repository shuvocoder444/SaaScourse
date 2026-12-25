import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone

from core.tenancy.models import TenantAwareModel, assign_next_tenant_serial


def convert_to_embed_url(url: str) -> str:
    """
    Converts YouTube (Standard, Unlisted, Live Streams, Shorts, Embeds) and Vimeo links
    into a clean, secure, responsive embed URL with zero-friction iframe compatibility.
    """
    if not url:
        return ""
    url = url.strip()

    yt_params = "modestbranding=1&rel=0&iv_load_policy=3&controls=1&showinfo=0&disablekb=0&playsinline=1&enablejsapi=1"

    # 1. YouTube Live Stream: https://www.youtube.com/live/VIDEO_ID or youtu.be/live/VIDEO_ID
    live_match = re.search(
        r"(?:youtube\.com|youtu\.be)/live/([a-zA-Z0-9_\-]+)", url, re.IGNORECASE
    )
    if live_match:
        video_id = live_match.group(1).split("?")[0].split("&")[0]
        return f"https://www.youtube.com/embed/{video_id}?{yt_params}"

    # 2. YouTube Shorts: https://www.youtube.com/shorts/VIDEO_ID
    shorts_match = re.search(
        r"(?:youtube\.com|youtu\.be)/shorts/([a-zA-Z0-9_\-]+)", url, re.IGNORECASE
    )
    if shorts_match:
        video_id = shorts_match.group(1).split("?")[0].split("&")[0]
        return f"https://www.youtube.com/embed/{video_id}?{yt_params}"

    # 3. YouTube Watch / youtu.be / standard embed / unlisted
    yt_match = re.search(
        r"(?:youtube\.com\/(?:[^\/]+\/.+\/|(?:v|e(?:mbed)?)\/|.*[?&]v=)|youtu\.be\/)([^\"&?\/\s]{11})",
        url,
        re.IGNORECASE,
    )
    if yt_match:
        video_id = yt_match.group(1)
        return f"https://www.youtube.com/embed/{video_id}?{yt_params}"

    # 4. Vimeo: https://vimeo.com/VIDEO_ID
    vimeo_match = re.search(
        r"vimeo\.com\/(?:channels\/(?:\w+\/)?|groups\/([^\/]*)\/videos\/|album\/(\d+)\/video\/|)(\d+)",
        url,
        re.IGNORECASE,
    )
    if vimeo_match:
        vimeo_id = vimeo_match.group(3)
        return f"https://player.vimeo.com/video/{vimeo_id}?badge=0&autopause=0&player_id=0&app_id=58479"

    # 5. Direct URL / already embed format
    if "youtube.com/embed/" in url and "?" not in url:
        return f"{url}?{yt_params}"
    return url


class AcademyBatch(TenantAwareModel):
    """Coaching center Batch & Session (e.g., HSC 27 / 2026-2027), strictly per-tenant."""

    batch_serial = models.PositiveIntegerField(default=0, db_index=True)
    name = models.CharField(max_length=150)
    session = models.CharField(max_length=100, blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] {self.name}" + (f" ({self.session})" if self.session else "")

    def save(self, *args, **kwargs):
        if not self.batch_serial and self.tenant_id:
            assign_next_tenant_serial(self, "batch_serial")
        super().save(*args, **kwargs)


class Course(TenantAwareModel):
    """A course offering published within a specific academy tenant."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        PUBLISHED = "PUBLISHED", "Published"
        ARCHIVED = "ARCHIVED", "Archived"

    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255)
    description = models.TextField(blank=True)
    intro_video_url = models.CharField(
        max_length=500,
        blank=True,
        default="",
        help_text="YouTube (Standard / Unlisted), YouTube Live, or Vimeo video URL for course intro / live class.",
    )
    thumbnail = models.ImageField(
        upload_to="courses/thumbnails/", null=True, blank=True
    )
    instructor = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="instructed_courses",
    )
    instructor_name = models.CharField(max_length=150, blank=True, default="")
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    price = models.DecimalField(max_digits=8, decimal_places=2, default=0.00)
    is_free = models.BooleanField(default=False)
    course_serial = models.PositiveIntegerField(default=0, db_index=True)
    batch = models.ForeignKey(
        "AcademyBatch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="courses",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    @property
    def embed_intro_video_url(self) -> str:
        """Returns iframe-ready YouTube / Live embed URL."""
        return convert_to_embed_url(self.intro_video_url)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "slug"],
                name="unique_course_slug_per_tenant",
            )
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] {self.title}"

    def save(self, *args, **kwargs):
        if not self.course_serial and self.tenant_id:
            assign_next_tenant_serial(self, "course_serial")
        super().save(*args, **kwargs)

    @property
    def first_lesson(self):
        """Returns the first lesson of the course in curriculum order."""
        return (
            Lesson.objects.filter(module__course=self)
            .order_by("module__order", "order")
            .first()
        )

    def get_user_progress(self, user):
        """Calculates completed lesson IDs, count, and overall percentage for a user."""
        total_lessons = Lesson.objects.filter(module__course=self).count()
        if not user or not user.is_authenticated:
            return {
                "completed_ids": set(),
                "total_lessons": total_lessons,
                "completed_count": 0,
                "percent": 0,
            }

        completed_ids = set(
            LessonProgress.objects.filter(
                user=user,
                lesson__module__course=self,
                is_completed=True,
            ).values_list("lesson_id", flat=True)
        )
        completed_count = len(completed_ids)
        percent = int(completed_count / total_lessons * 100) if total_lessons > 0 else 0

        return {
            "completed_ids": completed_ids,
            "total_lessons": total_lessons,
            "completed_count": completed_count,
            "percent": percent,
        }


class Module(TenantAwareModel):
    """A chapter or section within a Course."""

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="modules",
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["course", "order"],
                name="unique_module_order_per_course",
            )
        ]
        ordering = ["order"]

    def clean(self):
        if (
            self.course_id
            and self.tenant_id
            and self.tenant_id != self.course.tenant_id
        ):
            raise ValidationError(
                "Cross-tenant violation: Module tenant must match Course tenant."
            )

    def __str__(self):
        return f"{self.course.title} - Module: {self.title}"


class Lesson(TenantAwareModel):
    """An individual instructional unit (video, article, quiz) inside a Module."""

    class ContentType(models.TextChoices):
        VIDEO = "VIDEO", "Video Lesson"
        ARTICLE = "ARTICLE", "Text / Markdown Article"
        QUIZ = "QUIZ", "Interactive Quiz"

    module = models.ForeignKey(
        Module,
        on_delete=models.CASCADE,
        related_name="lessons",
    )
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255)
    content_type = models.CharField(
        max_length=20,
        choices=ContentType.choices,
        default=ContentType.VIDEO,
    )
    video_url = models.CharField(
        max_length=500,
        blank=True,
        default="",
        help_text="YouTube (Standard/Unlisted/Live), Vimeo, or Direct video URL.",
    )
    content = models.TextField(
        blank=True, help_text="Reading material in Markdown or HTML."
    )
    duration_minutes = models.PositiveIntegerField(default=0)
    order = models.PositiveIntegerField(default=0)
    is_preview = models.BooleanField(
        default=False,
        help_text="Allows public preview before enrollment.",
    )

    @property
    def embed_video_url(self) -> str:
        """Returns iframe-ready YouTube / Live embed URL."""
        return convert_to_embed_url(self.video_url)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["module", "slug"],
                name="unique_lesson_slug_per_module",
            ),
            models.UniqueConstraint(
                fields=["module", "order"],
                name="unique_lesson_order_per_module",
            ),
        ]
        ordering = ["order"]

    def clean(self):
        if (
            self.module_id
            and self.tenant_id
            and self.tenant_id != self.module.tenant_id
        ):
            raise ValidationError(
                "Cross-tenant violation: Lesson tenant must match Module tenant."
            )

    def __str__(self):
        return f"{self.module.title} - Lesson: {self.title}"

    def get_next_lesson(self):
        """Finds the next lesson in the current module or the first lesson in the subsequent module."""
        next_in_module = (
            Lesson.objects.filter(module=self.module, order__gt=self.order)
            .order_by("order")
            .first()
        )
        if next_in_module:
            return next_in_module

        # Subsequent module in the same course
        next_module = (
            Module.objects.filter(
                course=self.module.course, order__gt=self.module.order
            )
            .order_by("order")
            .first()
        )
        if next_module:
            return next_module.lessons.order_by("order").first()

        return None

    def get_previous_lesson(self):
        """Finds the previous lesson in the current module or the last lesson in the preceding module."""
        prev_in_module = (
            Lesson.objects.filter(module=self.module, order__lt=self.order)
            .order_by("-order")
            .first()
        )
        if prev_in_module:
            return prev_in_module

        prev_module = (
            Module.objects.filter(
                course=self.module.course, order__lt=self.module.order
            )
            .order_by("-order")
            .first()
        )
        if prev_module:
            return prev_module.lessons.order_by("-order").first()

        return None


class Enrollment(TenantAwareModel):
    """Student registration status for a course."""

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="enrollments",
    )
    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="enrollments",
    )
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.ACTIVE,
    )
    enrolled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "user", "course"],
                name="unique_user_course_enrollment",
            )
        ]
        ordering = ["-enrolled_at"]

    def clean(self):
        if (
            self.course_id
            and self.tenant_id
            and self.tenant_id != self.course.tenant_id
        ):
            raise ValidationError(
                "Cross-tenant violation: Enrollment tenant must match Course tenant."
            )

    def __str__(self):
        return f"{self.user.email} -> {self.course.title} ({self.status})"


class LessonProgress(TenantAwareModel):
    """Tracks a student's completion and access state for each lesson."""

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="lesson_progress",
    )
    lesson = models.ForeignKey(
        Lesson,
        on_delete=models.CASCADE,
        related_name="user_progress",
    )
    is_completed = models.BooleanField(default=False)
    completed_at = models.DateTimeField(null=True, blank=True)
    last_accessed_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "user", "lesson"],
                name="unique_user_lesson_progress",
            )
        ]

    def clean(self):
        if (
            self.lesson_id
            and self.tenant_id
            and self.tenant_id != self.lesson.tenant_id
        ):
            raise ValidationError(
                "Cross-tenant violation: Progress tenant must match Lesson tenant."
            )

    def __str__(self):
        state = "Completed" if self.is_completed else "In Progress"
        return f"{self.user.email} -> {self.lesson.title}: {state}"


class Book(TenantAwareModel):
    """Published Books and Publications for an academy tenant."""

    title = models.CharField(max_length=255)
    subtitle = models.CharField(max_length=255, blank=True)
    slug = models.SlugField(max_length=255)
    author = models.CharField(max_length=255, blank=True, default="একাডেমি ফ্যাকাল্টি")
    cover_image = models.ImageField(upload_to="books/covers/", null=True, blank=True)
    cover_url = models.URLField(blank=True, default="")
    price = models.DecimalField(max_digits=8, decimal_places=2, default=0.00)
    discount_price = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True
    )
    edition = models.CharField(max_length=100, blank=True, default="২০২৬ সংস্করণ")
    pages = models.PositiveIntegerField(default=0)
    in_stock = models.BooleanField(default=True)
    description = models.TextField(blank=True)
    preview_pdf_url = models.URLField(blank=True, default="")
    buy_url = models.CharField(max_length=500, blank=True, default="")
    is_featured = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "slug"],
                name="unique_book_slug_per_tenant",
            )
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] Book: {self.title}"

    @property
    def get_cover_url(self):
        if self.cover_image:
            return self.cover_image.url
        return self.cover_url or ""


class FreeResource(TenantAwareModel):
    """Downloadable Free Resources: PDFs, Model Tests, Suggestions, Lecture Sheets."""

    class ResourceType(models.TextChoices):
        PDF_NOTE = "PDF_NOTE", "PDF নোট ও শিট"
        MODEL_TEST = "MODEL_TEST", "মডেল টেস্ট ও প্রশ্নব্যাংক"
        LECTURE_SHEET = "LECTURE_SHEET", "লেকচার শিট"
        SUGGESTION = "SUGGESTION", "পরীক্ষার সাজেশন"
        VIDEO_GUIDE = "VIDEO_GUIDE", "ভিডিও গাইড"

    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255)
    resource_type = models.CharField(
        max_length=50,
        choices=ResourceType.choices,
        default=ResourceType.PDF_NOTE,
    )
    category = models.CharField(
        max_length=100,
        default="এইচএসসি ও ভর্তি",
        help_text="e.g. HSC, DU, Medical, BUET",
    )
    file = models.FileField(upload_to="resources/files/", null=True, blank=True)
    file_url = models.URLField(
        blank=True, default="", help_text="External Google Drive / Dropbox link"
    )
    video_url = models.URLField(blank=True, default="")
    description = models.TextField(blank=True)
    download_count = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "slug"],
                name="unique_resource_slug_per_tenant",
            )
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] Resource: {self.title}"

    @property
    def get_download_link(self):
        if self.file:
            return self.file.url
        return self.file_url or "#"


class BlogPost(TenantAwareModel):
    """Academic and Admission Articles/Blogs for an academy tenant."""

    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255)
    author_name = models.CharField(max_length=150, default="একাডেমি টিম")
    category = models.CharField(
        max_length=100, default="ভর্তি পরামর্শ", help_text="e.g. প্রস্তুতি কৌশল, নোটিশ, টিপস"
    )
    cover_image = models.ImageField(upload_to="blog/covers/", null=True, blank=True)
    cover_url = models.URLField(blank=True, default="")
    excerpt = models.TextField(blank=True, help_text="Short teaser summary")
    content = models.TextField(
        blank=True, help_text="Full post content (Markdown or HTML)"
    )
    views_count = models.PositiveIntegerField(default=0)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "slug"],
                name="unique_blog_slug_per_tenant",
            )
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] Blog: {self.title}"

    @property
    def get_cover_url(self):
        if self.cover_image:
            return self.cover_image.url
        return self.cover_url or ""


class GalleryImage(TenantAwareModel):
    """Community photo moments & success stories gallery for landing page."""

    title = models.CharField(max_length=200, blank=True)
    image = models.ImageField(upload_to="gallery/", null=True, blank=True)
    image_url = models.URLField(blank=True, default="")
    order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "-created_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] Gallery: {self.title or self.id}"

    @property
    def get_image_url(self):
        if self.image:
            return self.image.url
        return self.image_url or ""


# =====================================================================
# STUDENT DASHBOARD MODULES
# =====================================================================


class FeedPost(TenantAwareModel):
    """Community news feed & student blog posts for an academy."""

    class Category(models.TextChoices):
        ANNOUNCEMENT = "announcement", "📢 নোটিশ / ঘোষণা"
        STUDY_TIPS = "tips", "💡 স্টাডি টিপস ও ট্রিকস"
        QUESTION = "question", "❓ প্রশ্ন ও সমাধান"
        MOTIVATION = "motivation", "🔥 মোটিভেশন ও অভিজ্ঞতা"
        GENERAL = "general", "📢 সাধারণ আলোচনা"

    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="feed_posts",
    )
    title = models.CharField(max_length=255, blank=True)
    content = models.TextField()
    category = models.CharField(
        max_length=50,
        choices=Category.choices,
        default=Category.GENERAL,
    )
    image = models.ImageField(upload_to="feed/images/", null=True, blank=True)
    image_url = models.URLField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] Post by {self.author.get_full_name() or self.author.email}: {self.content[:30]}"

    @property
    def likes_count(self):
        return self.likes.count()

    @property
    def comments_count(self):
        return self.comments.count()


class FeedLike(TenantAwareModel):
    """Like / React on a feed post."""

    post = models.ForeignKey(FeedPost, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "post", "user"],
                name="unique_feed_post_like_per_user",
            )
        ]


class FeedComment(TenantAwareModel):
    """Comments on a student feed post."""

    post = models.ForeignKey(
        FeedPost, on_delete=models.CASCADE, related_name="comments"
    )
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


class ClassRoutine(TenantAwareModel):
    """Class timetable and live class schedule for students."""

    class DayOfWeek(models.TextChoices):
        SATURDAY = "sat", "শনিবার (Saturday)"
        SUNDAY = "sun", "রবিবার (Sunday)"
        MONDAY = "mon", "সোমবার (Monday)"
        TUESDAY = "tue", "মঙ্গলবার (Tuesday)"
        WEDNESDAY = "wed", "বুধবার (Wednesday)"
        THURSDAY = "thu", "বৃহস্পতিবার (Thursday)"
        FRIDAY = "fri", "শুক্রবার (Friday)"

    course = models.ForeignKey(
        Course, on_delete=models.CASCADE, related_name="routines"
    )
    day = models.CharField(
        max_length=20, choices=DayOfWeek.choices, default=DayOfWeek.SATURDAY
    )
    start_time = models.CharField(max_length=50, help_text="e.g. 08:00 PM")
    end_time = models.CharField(max_length=50, blank=True, help_text="e.g. 09:30 PM")
    subject = models.CharField(max_length=200, help_text="e.g. উচ্চতর গণিত - ক্যালকুলাস")
    mentor_name = models.CharField(max_length=150, default="অভিজ্ঞ মেন্টর")
    live_url = models.URLField(
        blank=True, default="", help_text="Zoom / Google Meet / YouTube Live link"
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["day", "start_time"]

    def __str__(self):
        return f"[{self.tenant.slug}] {self.get_day_display()} - {self.subject} ({self.start_time})"


class StudentResult(TenantAwareModel):
    """Academic and test results published for a student."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="academic_results",
    )
    exam_title = models.CharField(
        max_length=255, help_text="e.g. DU ICU উইকলি মডেল টেস্ট ০১"
    )
    course_name = models.CharField(max_length=200, blank=True)
    subject = models.CharField(max_length=150, default="পূর্ণাঙ্গ পরীক্ষা")
    total_marks = models.DecimalField(max_digits=6, decimal_places=2, default=100.00)
    obtained_marks = models.DecimalField(max_digits=6, decimal_places=2, default=0.00)
    grade = models.CharField(max_length=20, default="A+")
    merit_position = models.PositiveIntegerField(null=True, blank=True)
    total_participants = models.PositiveIntegerField(null=True, blank=True)
    remarks = models.CharField(
        max_length=255, blank=True, default="দারুণ প্রস্তুতি! নিয়মিত রিভিশন চালিয়ে যান।"
    )
    published_date = models.DateField(auto_now_add=True)

    class Meta:
        ordering = ["-published_date", "-id"]

    def __str__(self):
        return f"{self.student.email} - {self.exam_title} ({self.obtained_marks}/{self.total_marks})"

    @property
    def percentage(self):
        if self.total_marks and self.total_marks > 0:
            return int((self.obtained_marks / self.total_marks) * 100)
        return 0


class SupportThread(TenantAwareModel):
    """Direct support / chat conversation between a student and academy staff."""

    class Status(models.TextChoices):
        OPEN = "open", "সক্রিয় / Open"
        IN_PROGRESS = "in_progress", "পর্যালোচনা চলছে / In Progress"
        RESOLVED = "resolved", "সমাধান হয়েছে / Resolved"

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="support_threads",
    )
    subject = models.CharField(max_length=255, help_text="বিষয় বা সমস্যার বিবরণ")
    category = models.CharField(max_length=100, default="কোর্স ও ক্লাস সংক্রান্ত")
    status = models.CharField(
        max_length=30, choices=Status.choices, default=Status.OPEN
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] Support: {self.subject} ({self.student.email})"


class SupportChatMessage(TenantAwareModel):
    """An individual text message in a support thread."""

    thread = models.ForeignKey(
        SupportThread, on_delete=models.CASCADE, related_name="messages"
    )
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    message = models.TextField()
    is_staff_reply = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]

    def __str__(self):
        return f"Message by {self.sender.email}: {self.message[:30]}"


class StudentInvoice(TenantAwareModel):
    """Official payment invoices and billing receipts."""

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="invoices",
    )
    invoice_no = models.CharField(max_length=50, unique=True)
    item_title = models.CharField(
        max_length=255, help_text="Course or Book purchase name"
    )
    amount = models.DecimalField(max_digits=8, decimal_places=2)
    payment_method = models.CharField(max_length=50, default="bKash Online Gateway")
    transaction_id = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(max_length=30, default="PAID")
    paid_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-paid_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] Invoice {self.invoice_no}: ৳{self.amount}"


class BookOrder(TenantAwareModel):
    """Storefront book orders placed by a student."""

    class Status(models.TextChoices):
        PENDING = "pending", "অপেক্ষমান (Pending)"
        PROCESSING = "processing", "প্যাকিং চলছে (Processing)"
        SHIPPED = "shipped", "কুরিয়ারে পাঠানো হয়েছে (Shipped)"
        DELIVERED = "delivered", "ডেলিভারি সম্পন্ন (Delivered)"
        CANCELLED = "cancelled", "বাতিল (Cancelled)"

    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="book_orders",
    )
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name="orders")
    quantity = models.PositiveIntegerField(default=1)
    total_amount = models.DecimalField(max_digits=8, decimal_places=2)
    shipping_address = models.TextField()
    phone_number = models.CharField(max_length=50)
    courier_name = models.CharField(
        max_length=100, default="Steadfast Courier / Sundarban"
    )
    tracking_number = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(
        max_length=30, choices=Status.choices, default=Status.PROCESSING
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Order #{self.id}: {self.book.title} -> {self.student.email} ({self.status})"


class StudentClub(TenantAwareModel):
    """Subject and interest-based student study clubs."""

    title = models.CharField(max_length=200)
    slug = models.SlugField(max_length=200)
    description = models.TextField(blank=True)
    category = models.CharField(max_length=100, default="বিশ্ববিদ্যালয় ভর্তি")
    icon = models.CharField(max_length=20, default="🏛️")
    cover_image_url = models.URLField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "slug"],
                name="unique_club_slug_per_tenant",
            )
        ]
        ordering = ["title"]

    def __str__(self):
        return f"[{self.tenant.slug}] Club: {self.title}"

    @property
    def members_count(self):
        return self.memberships.count()

    @property
    def posts_count(self):
        return self.posts.count()


class ClubMembership(TenantAwareModel):
    """Student membership in a study club."""

    club = models.ForeignKey(
        StudentClub, on_delete=models.CASCADE, related_name="memberships"
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="club_memberships",
    )
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "club", "user"],
                name="unique_club_membership_per_user",
            )
        ]


class ClubPost(TenantAwareModel):
    """Post created inside a student club group."""

    club = models.ForeignKey(
        StudentClub, on_delete=models.CASCADE, related_name="posts"
    )
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    title = models.CharField(max_length=255, blank=True)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.club.title} - Post by {self.author.email}"

    @property
    def likes_count(self):
        return self.likes.count()

    @property
    def comments_count(self):
        return self.comments.count()


class ClubLike(TenantAwareModel):
    """Like on a club post."""

    post = models.ForeignKey(ClubPost, on_delete=models.CASCADE, related_name="likes")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "post", "user"],
                name="unique_club_post_like_per_user",
            )
        ]


class ClubComment(TenantAwareModel):
    """Comment on a club post."""

    post = models.ForeignKey(
        ClubPost, on_delete=models.CASCADE, related_name="comments"
    )
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    content = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at"]


# =====================================================================
# ONLINE MCQ EXAM ENGINE MODELS
# =====================================================================


class Exam(TenantAwareModel):
    """Online MCQ Exam / Quiz created by an Academy Instructor."""

    course = models.ForeignKey(
        Course,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="exams",
        help_text="ঐচ্ছিক: কোনো নির্দিষ্ট কোর্সের সাথে যুক্ত করতে পারেন",
    )
    batch = models.ForeignKey(
        "AcademyBatch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="exams",
    )
    title = models.CharField(
        max_length=255, help_text="পরীক্ষার শিরোনাম (যেমন: ভেক্টর সাপ্তাহিক মডেল টেস্ট)"
    )
    slug = models.SlugField(max_length=255)
    exam_serial = models.PositiveIntegerField(default=0, db_index=True)
    description = models.TextField(blank=True, help_text="পরীক্ষার সিলেবাস ও নির্দেশিকা")
    exam_type = models.CharField(
        max_length=20,
        choices=[("mcq", "MCQ"), ("written", "Written (লিখিত)"), ("both", "Combined (MCQ + Written)")],
        default="mcq",
        help_text="পরীক্ষার ধরন: MCQ নাকি Written",
    )
    duration_minutes = models.PositiveIntegerField(
        default=30, help_text="পরীক্ষার সময়কাল (মিনিটে)"
    )
    pass_mark = models.DecimalField(
        max_digits=5, decimal_places=2, default=40.00, help_text="পাস মার্ক বা পার্সেন্টেজ"
    )
    negative_mark_per_question = models.DecimalField(
        max_digits=4,
        decimal_places=2,
        default=0.25,
        help_text="প্রতি ভুল উত্তরের জন্য কাটা নম্বর (যেমন: 0.25)",
    )
    total_marks = models.DecimalField(max_digits=6, decimal_places=2, default=100.00)
    thumbnail = models.ImageField(
        upload_to="exams/thumbnails/", null=True, blank=True, help_text="পরীক্ষার থাম্বনেইল ছবি"
    )
    thumbnail_url = models.URLField(blank=True, default="", help_text="ঐচ্ছিক ইমেজ URL")
    show_pass_mark = models.BooleanField(
        default=True, help_text="MCQ পরীক্ষায় পাস মার্ক প্রদর্শন করবেন কিনা"
    )
    show_negative_mark = models.BooleanField(
        default=True, help_text="MCQ পরীক্ষায় নেগেটিভ মার্কিং প্রদর্শন করবেন কিনা"
    )
    is_published = models.BooleanField(default=True)
    is_free = models.BooleanField(
        default=True, help_text="বিনামূল্যে সবার জন্য উন্মুক্ত কিনা"
    )
    price = models.DecimalField(
        max_digits=8, decimal_places=2, default=0.00, help_text="পরীক্ষার ফি (৳)"
    )
    show_on_frontend = models.BooleanField(
        default=True, help_text="ফ্রন্টএন্ড ওয়েবসাইটে দেখাবে কিনা"
    )
    show_on_student_dashboard = models.BooleanField(
        default=True, help_text="স্টুডেন্ট ড্যাশবোর্ডে দেখাবে কিনা"
    )
    start_time = models.DateTimeField(
        null=True, blank=True, help_text="পরীক্ষা শুরুর তারিখ ও সময় (শিডিউল অনুযায়ী প্রকাশ)"
    )
    end_time = models.DateTimeField(
        null=True, blank=True, help_text="পরীক্ষা সমাপ্তির তারিখ ও সময়"
    )
    max_attempts = models.PositiveIntegerField(
        default=1, help_text="সর্বোচ্চ কতবার পরীক্ষা দেওয়া যাবে (ডিফল্ট: ১)"
    )
    shuffle_questions = models.BooleanField(
        default=False, help_text="প্রতি শিক্ষার্থীর জন্য প্রশ্ন এলোমেলো (Shuffle) দেখাবে কিনা"
    )
    shuffle_options = models.BooleanField(
        default=False, help_text="অপশন এলোমেলো (Shuffle) দেখাবে কিনা"
    )
    enable_tab_switch_warning = models.BooleanField(
        default=False, help_text="পরীক্ষার সময় ট্যাব পরিবর্তন করলে ওয়ার্নিং দেখাবে কিনা"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "slug"],
                name="unique_exam_slug_per_tenant",
            )
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] Exam: {self.title} ({self.duration_minutes}m)"

    def save(self, *args, **kwargs):
        if not self.exam_serial and self.tenant_id:
            assign_next_tenant_serial(self, "exam_serial")
        super().save(*args, **kwargs)

    @property
    def get_thumbnail_url(self):
        if self.thumbnail:
            return self.thumbnail.url
        return self.thumbnail_url or ""

    @property
    def questions_count(self):
        return self.questions.count()

    @property
    def calculated_total_marks(self):
        total = self.questions.aggregate(total=models.Sum("marks"))["total"]
        return total or self.total_marks

    def get_absolute_url(self):
        return f"/exams/{self.slug}/"

    @property
    def should_display_pass_mark(self):
        try:
            return bool(self.show_pass_mark and float(self.pass_mark or 0) > 0)
        except (ValueError, TypeError):
            return False

    @property
    def should_display_negative_mark(self):
        try:
            return bool(self.show_negative_mark and float(self.negative_mark_per_question or 0) > 0)
        except (ValueError, TypeError):
            return False

    @property
    def schedule_status(self):
        from django.utils import timezone
        now = timezone.now()
        if self.start_time and now < self.start_time:
            return "upcoming"
        if self.end_time and now > self.end_time:
            return "ended"
        return "running"

    @property
    def is_schedule_active(self):
        return self.schedule_status == "running"


class ExamGroup(TenantAwareModel):
    """
    MCQ Exam Group / Model Test Series Bundle:
    Bundles multiple subject exams (e.g. বাংলা, ইংরেজি, আইসিটি) together
    with its own pricing (Free/Paid), thumbnail, and syllabus.
    Supports nested hierarchy (parent group -> sub-groups/subjects -> exams).
    """
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="subgroups",
        help_text="মূল এক্সাম গ্রুপ (সাব-গ্রুপ বা বিষয়ের ক্ষেত্রে মূল গ্রুপের অধীনে থাকবে)",
    )
    category = models.ForeignKey(
        "ExamCategory",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="groups",
        help_text="প্রশ্নব্যাংক ক্যাটাগরি (মডেল টেস্ট, প্রতিষ্ঠান ভিত্তিক, বিষয় ভিত্তিক)",
    )
    batch = models.ForeignKey(
        "AcademyBatch",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="exam_groups",
    )
    stream_target = models.CharField(
        max_length=50,
        blank=True,
        default="varsity",
        help_text="টার্গেট ফিল্ড: engineering, varsity, medical, unit_change",
    )
    gradient_color = models.CharField(
        max_length=50,
        blank=True,
        default="red",
        help_text="কার্ডের রঙ: red, teal, blue, orange, purple, green, sky, etc.",
    )
    institution_logo = models.CharField(
        max_length=255,
        blank=True,
        default="",
        help_text="ঐচ্ছিক প্রতিষ্ঠানের লোগো বা মনোগ্রাম টেক্সট/URL",
    )
    title = models.CharField(
        max_length=255, help_text="এক্সাম গ্রুপের শিরোনাম (যেমন: এইচএসসি ২০২৬ কম্বাইন্ড মডেল টেস্ট)"
    )
    slug = models.SlugField(max_length=255)
    group_serial = models.PositiveIntegerField(default=0, db_index=True)
    thumbnail = models.ImageField(
        upload_to="exams/groups/thumbnails/", null=True, blank=True, help_text="গ্রুপের থাম্বনেইল ছবি"
    )
    thumbnail_url = models.URLField(blank=True, default="", help_text="ঐচ্ছিক ব্যানার ইমেজ URL")
    description = models.TextField(blank=True, help_text="গ্রুপের বিবরণ ও সিলেবাস")
    is_free = models.BooleanField(default=True, help_text="বিনামূল্যে সবার জন্য উন্মুক্ত কিনা")
    price = models.DecimalField(max_digits=8, decimal_places=2, default=0.00, help_text="রেগুলার ফি (৳)")
    discount_price = models.DecimalField(
        max_digits=8, decimal_places=2, null=True, blank=True, help_text="ডিসকাউন্ট অফার ফি (৳)"
    )
    exams = models.ManyToManyField(
        "Exam", related_name="groups", blank=True, help_text="গ্রুপের অন্তর্ভুক্ত পরীক্ষাসমূহ"
    )
    is_published = models.BooleanField(default=True)
    show_on_frontend = models.BooleanField(
        default=True, help_text="ফ্রন্টএন্ড ওয়েবসাইটে দেখাবে কিনা"
    )
    show_on_student_dashboard = models.BooleanField(
        default=True, help_text="স্টুডেন্ট ড্যাশবোর্ডে দেখাবে কিনা"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "slug"],
                name="unique_exam_group_slug_per_tenant",
            )
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] Group: {self.title} ({self.exams.count()} exams)"

    def save(self, *args, **kwargs):
        if not self.group_serial and self.tenant_id:
            assign_next_tenant_serial(self, "group_serial")
        super().save(*args, **kwargs)

    @property
    def get_thumbnail_url(self):
        if self.thumbnail:
            return self.thumbnail.url
        return self.thumbnail_url or ""

    @property
    def effective_price(self):
        if self.is_free:
            return 0.00
        if self.discount_price is not None and self.discount_price >= 0:
            return self.discount_price
        return self.price

    def get_all_exams(self):
        """Returns QuerySet or list of all exams belonging to this group and its subgroups."""
        direct_exams = list(self.exams.all())
        sub_exams = []
        for sg in self.subgroups.filter(is_published=True).prefetch_related("exams"):
            sub_exams.extend(list(sg.exams.all()))
        # Unique exams while preserving order
        seen = set()
        all_e = []
        for e in direct_exams + sub_exams:
            if e.id not in seen:
                seen.add(e.id)
                all_e.append(e)
        return all_e

    @property
    def total_questions_count(self):
        all_exams = self.get_all_exams()
        return sum(e.questions.count() for e in all_exams)

    @property
    def total_duration_minutes(self):
        all_exams = self.get_all_exams()
        return sum(e.duration_minutes for e in all_exams)

    def get_absolute_url(self):
        return f"/exams/groups/{self.slug}/"


class ExamGroupEnrollment(TenantAwareModel):
    """Student registration and access record for an ExamGroup."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="exam_group_enrollments",
    )
    group = models.ForeignKey(
        ExamGroup,
        on_delete=models.CASCADE,
        related_name="enrollments",
    )
    is_paid = models.BooleanField(default=True)
    paid_amount = models.DecimalField(max_digits=8, decimal_places=2, default=0.00)
    payment_method = models.CharField(max_length=50, default="Free")
    transaction_id = models.CharField(max_length=100, blank=True, default="")
    enrolled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "user", "group"],
                name="unique_user_exam_group_enrollment",
            )
        ]
        ordering = ["-enrolled_at"]

    def __str__(self):
        return f"{self.user.email} -> Group: {self.group.title} ({'Paid' if self.is_paid else 'Pending'})"


class ExamEnrollment(TenantAwareModel):
    """Student registration and access record for an individual paid/free Exam."""
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="exam_enrollments",
    )
    exam = models.ForeignKey(
        Exam,
        on_delete=models.CASCADE,
        related_name="enrollments",
    )
    is_paid = models.BooleanField(default=True)
    paid_amount = models.DecimalField(max_digits=8, decimal_places=2, default=0.00)
    payment_method = models.CharField(max_length=50, default="Free")
    transaction_id = models.CharField(max_length=100, blank=True, default="")
    enrolled_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "user", "exam"],
                name="unique_user_exam_enrollment",
            )
        ]
        ordering = ["-enrolled_at"]

    def __str__(self):
        return f"{self.user.email} -> Exam: {self.exam.title} ({'Paid' if self.is_paid else 'Pending'})"


class ExamQuestion(TenantAwareModel):
    """An individual MCQ question belonging to an Exam."""

    class CorrectOption(models.TextChoices):
        A = "A", "অপশন ক (A)"
        B = "B", "অপশন খ (B)"
        C = "C", "অপশন গ (C)"
        D = "D", "অপশন ঘ (D)"

    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="questions")
    question_type = models.CharField(
        max_length=20,
        choices=[("mcq", "MCQ"), ("written", "Written (লিখিত)")],
        default="mcq",
        help_text="প্রশ্নের ধরন",
    )
    question_text = models.TextField(help_text="প্রশ্নটি লিখুন (ম্যাথ ফর্মুলা বা টেক্সট)")
    image = models.ImageField(
        upload_to="exams/questions/",
        null=True,
        blank=True,
        help_text="প্রশ্নের চিত্র বা ডায়াগ্রাম ফাইল",
    )
    image_url = models.URLField(
        blank=True, default="", help_text="ঐচ্ছিক: কোনো চিত্র বা ডায়াগ্রামের লিংক"
    )
    option_a = models.CharField(max_length=500, help_text="অপশন ক")
    option_b = models.CharField(max_length=500, help_text="অপশন খ")
    option_c = models.CharField(max_length=500, help_text="অপশন গ")
    option_d = models.CharField(max_length=500, help_text="অপশন ঘ")
    correct_option = models.CharField(
        max_length=2, choices=CorrectOption.choices, default=CorrectOption.A
    )
    explanation = models.TextField(blank=True, help_text="সঠিক উত্তরের ব্যাখ্যা ও সমাধান কৌশল")
    marks = models.DecimalField(max_digits=4, decimal_places=2, default=1.00)
    order = models.PositiveIntegerField(default=1)
    source_master_id = models.PositiveIntegerField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Reference ID from global MasterMCQ (copied for tenant isolation)",
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    @property
    def get_image_url(self):
        if self.image:
            try:
                return self.image.url
            except Exception:
                pass
        return self.image_url or ""

    def __str__(self):
        return f"{self.exam.title} - Q{self.order}: {self.question_text[:30]}"

    @property
    def is_english(self):
        """Returns True if the question text does not contain Bengali Unicode characters and has English letters."""
        import re
        bengali_chars = len(re.findall(r'[\u0980-\u09FF]', self.question_text or ""))
        if bengali_chars > 0:
            return False
        english_chars = len(re.findall(r'[a-zA-Z]', self.question_text or ""))
        return english_chars > 0

    @property
    def opt_a_label(self):
        return "A" if self.is_english else "ক"

    @property
    def opt_b_label(self):
        return "B" if self.is_english else "খ"

    @property
    def opt_c_label(self):
        return "C" if self.is_english else "গ"

    @property
    def opt_d_label(self):
        return "D" if self.is_english else "ঘ"


class ExamAttempt(TenantAwareModel):
    """Student's exam submission, score calculation and answer record."""

    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="attempts")
    student = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="exam_attempts",
    )
    score = models.DecimalField(max_digits=6, decimal_places=2, default=0.00)
    total_marks = models.DecimalField(max_digits=6, decimal_places=2, default=0.00)
    correct_count = models.PositiveIntegerField(default=0)
    wrong_count = models.PositiveIntegerField(default=0)
    skipped_count = models.PositiveIntegerField(default=0)
    is_passed = models.BooleanField(default=False)
    answers_json = models.JSONField(
        default=dict, help_text="Keyed by question_id: selected_option"
    )
    written_answers = models.JSONField(
        default=dict,
        blank=True,
        help_text="লিখিত উত্তরের বিবরণ {'q_id': 'text / file_url'}",
    )
    written_file = models.FileField(
        upload_to="exams/written_submissions/",
        null=True,
        blank=True,
        help_text="খাতার ছবি বা পিডিএফ ফাইল",
    )
    is_evaluated = models.BooleanField(
        default=True,
        help_text="লিখিত পরীক্ষার খাতা মূল্যায়ন হয়েছে কিনা",
    )
    instructor_feedback = models.TextField(
        blank=True,
        default="",
        help_text="শিক্ষকের মন্তব্য ও ফিডব্যাক",
    )
    institution_name = models.CharField(
        max_length=255,
        blank=True,
        default="",
        verbose_name="কলেজ বা প্রতিষ্ঠানের নাম",
    )
    batch_or_session = models.CharField(
        max_length=100,
        blank=True,
        default="",
        verbose_name="ব্যাচ বা সেশন বা শ্রেণি",
    )
    time_taken_seconds = models.PositiveIntegerField(default=0)
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-submitted_at"]

    def __str__(self):
        return f"{self.student.email} -> {self.exam.title}: Score {self.score}/{self.total_marks}"

    @property
    def percentage(self):
        if self.total_marks and self.total_marks > 0:
            return round((float(self.score) / float(self.total_marks)) * 100, 1)
        return 0.0


class FinancialLedger(TenantAwareModel):
    """
    Complete Financial Accounts Ledger for Course Management Studio:
    Tracks Income, Expense, Course Sales, Honorarium, and Cash Balance.
    """

    class TransactionType(models.TextChoices):
        INCOME = "income", "আয় (Income)"
        EXPENSE = "expense", "ব্যয় (Expense)"

    class Category(models.TextChoices):
        # Income Categories
        COURSE_FEE = "course_fee", "কোর্স ফি / ভর্তি"
        BOOK_SALE = "book_sale", "বই বিক্রয়"
        OFFLINE_PAYMENT = "offline_payment", "অফলাইন ফি / ক্যাশ"
        OTHER_INCOME = "other_income", "অন্যান্য আয়"
        # Expense Categories
        INSTRUCTOR_SALARY = "instructor_salary", "শিক্ষক / মেন্টর সম্মানী"
        MARKETING_ADS = "marketing_ads", "মার্কেটিং ও ফেসবুক অ্যাড"
        SERVER_SOFTWARE = "server_software", "সার্ভার, ডোমেন ও সফটওয়্যার"
        OFFICE_RENT_UTILITY = "office_utility", "অফিস ভাড়া ও ইউটিলিটি"
        OTHER_EXPENSE = "other_expense", "অন্যান্য ব্যয়"

    title = models.CharField(max_length=255, help_text="বিবরণ / শিরোনাম")
    transaction_type = models.CharField(
        max_length=20, choices=TransactionType.choices, default=TransactionType.INCOME
    )
    category = models.CharField(
        max_length=50, choices=Category.choices, default=Category.COURSE_FEE
    )
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    payment_method = models.CharField(
        max_length=50, default="bKash", help_text="bKash, Nagad, Rocket, Bank, Cash"
    )
    reference_no = models.CharField(
        max_length=100,
        blank=True,
        default="",
        help_text="TrxID / Invoice No / Receipt No",
    )
    notes = models.TextField(blank=True, default="")
    transaction_date = models.DateField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-transaction_date", "-id"]

    def __str__(self):
        return f"[{self.tenant.slug}] {self.get_transaction_type_display()} - {self.title}: ৳{self.amount}"


class LiveClassSession(TenantAwareModel):
    """
    Live Online Class management: Zoom, Google Meet, YouTube Live, or Facebook Live.
    """

    class Platform(models.TextChoices):
        ZOOM = "zoom", "Zoom Meeting"
        MEET = "meet", "Google Meet"
        YOUTUBE_LIVE = "youtube_live", "YouTube Live"
        FACEBOOK_LIVE = "facebook_live", "Facebook Live"
        CUSTOM = "custom", "অন্যান্য লাইভ লিংক"

    class Status(models.TextChoices):
        UPCOMING = "upcoming", "আসন্ন (Upcoming)"
        LIVE_NOW = "live_now", "🔴 লাইভ চলছে (Live Now)"
        COMPLETED = "completed", "সম্পন্ন (Completed)"

    course = models.ForeignKey(
        Course,
        on_delete=models.CASCADE,
        related_name="live_sessions",
        null=True,
        blank=True,
    )
    title = models.CharField(max_length=255, help_text="লাইভ ক্লাসের বিষয় / শিরোনাম")
    platform = models.CharField(
        max_length=30, choices=Platform.choices, default=Platform.ZOOM
    )
    meeting_url = models.URLField(
        max_length=500, help_text="Zoom/Meet/YouTube Live URL"
    )
    meeting_id = models.CharField(
        max_length=100, blank=True, default="", help_text="Meeting ID (ঐচ্ছিক)"
    )
    passcode = models.CharField(
        max_length=100, blank=True, default="", help_text="Passcode / Password (ঐচ্ছিক)"
    )
    instructor_name = models.CharField(max_length=150, default="কোর্স ইন্সট্রাক্টর")
    scheduled_at = models.DateTimeField(help_text="লাইভ ক্লাসের তারিখ ও সময়")
    duration_minutes = models.PositiveIntegerField(default=60)
    status = models.CharField(
        max_length=20, choices=Status.choices, default=Status.UPCOMING
    )
    recording_url = models.URLField(
        max_length=500, blank=True, default="", help_text="ক্লাস শেষের রেকর্ডিং লিংক"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-scheduled_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] Live: {self.title} ({self.scheduled_at})"


# ==============================================================================
# QUESTION BANK & TOPIC-BASED MOCK EXAM SYSTEM
# ==============================================================================

class ExamCategory(TenantAwareModel):
    """
    Categories for Question Bank & Model Tests:
    e.g., 'মডেল টেস্ট', 'প্রতিষ্ঠান ভিত্তিক', 'বিষয় ভিত্তিক'
    Created and managed by Tenant in Tenant Dashboard.
    """
    class CategoryType(models.TextChoices):
        MODEL_TEST = "model_test", "মডেল টেস্ট"
        INSTITUTIONAL = "institutional", "প্রতিষ্ঠান ভিত্তিক"
        SUBJECT_WISE = "subject_wise", "বিষয় ভিত্তিক"
        CUSTOM = "custom", "কাস্টম ক্যাটাগরি"

    name = models.CharField(max_length=150, help_text="ক্যাটাগরির নাম (যেমন: মডেল টেস্ট)")
    slug = models.SlugField(max_length=150)
    category_type = models.CharField(
        max_length=30, choices=CategoryType.choices, default=CategoryType.MODEL_TEST
    )
    description = models.TextField(blank=True, default="")
    order = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "Exam Category"
        verbose_name_plural = "Exam Categories"

    def __str__(self):
        return f"[{self.tenant.slug}] Category: {self.name}"


class QuestionSubject(TenantAwareModel):
    """
    Academic / Admission Subject:
    e.g. পদার্থবিজ্ঞান, রসায়ন, গণিত, জীববিজ্ঞান, বাংলা, English, সাধারণ জ্ঞান, etc.
    """
    name = models.CharField(max_length=100, help_text="বিষয়ের নাম (যেমন: পদার্থবিজ্ঞান)")
    slug = models.SlugField(max_length=100)
    icon_class = models.CharField(max_length=50, default="fa-solid fa-atom", help_text="FontAwesome icon class")
    color_code = models.CharField(max_length=30, default="emerald", help_text="Color identifier (emerald, rose, sky, amber, etc.)")
    order = models.PositiveIntegerField(default=1)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.name


class QuestionPaper(TenantAwareModel):
    """
    Paper of a subject:
    e.g., ১ম পত্র, ২য় পত্র
    """
    subject = models.ForeignKey(QuestionSubject, on_delete=models.CASCADE, related_name="papers")
    paper_number = models.PositiveIntegerField(default=1, help_text="1 for ১ম পত্র, 2 for ২য় পত্র")
    name = models.CharField(max_length=100, default="১ম পত্র", help_text="পত্রের নাম (যেমন: ১ম পত্র)")

    class Meta:
        ordering = ["paper_number", "id"]

    def __str__(self):
        return f"{self.subject.name} - {self.name}"


class QuestionChapter(TenantAwareModel):
    """
    Chapter belonging to a paper:
    e.g., ভৌতজগৎ ও পরিমাপ, ভেক্টর, গতিবিদ্যা, কাজ ক্ষমতা ও শক্তি, ইত্যাদি
    """
    paper = models.ForeignKey(QuestionPaper, on_delete=models.CASCADE, related_name="chapters")
    name = models.CharField(max_length=200, help_text="অধ্যায়ের নাম (যেমন: ভেক্টর)")
    order = models.PositiveIntegerField(default=1)
    total_questions_count = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"{self.paper.subject.name} {self.paper.name} - {self.name}"


class PresetExam(TenantAwareModel):
    """
    Preset University / Board format mock test:
    e.g. SUST A, BUET, DU A, DU B, RU A, etc.
    """
    name = models.CharField(max_length=150, help_text="প্রিসেট পরীক্ষার নাম (যেমন: SUST A)")
    slug = models.SlugField(max_length=150)
    distribution_details = models.TextField(
        default="পদার্থবিজ্ঞান - ২০\nরসায়ন - ২০\nউচ্চতর গণিত - ২০\nঐচ্ছিক (যেকোন ১টি): জীববিজ্ঞান বা English",
        help_text="প্রশ্ন বণ্টনের বিবরণ"
    )
    duration_minutes = models.PositiveIntegerField(default=90, help_text="মোট সময় মিনিট")
    total_questions = models.PositiveIntegerField(default=80)
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return f"[{self.tenant.slug}] Preset: {self.name}"


class Coupon(TenantAwareModel):
    """Discount coupon code for academy courses and exam packages."""

    code = models.CharField(max_length=50, help_text="যেমন: HSC20, EID50")
    discount_percent = models.PositiveIntegerField(default=10, help_text="ছাড়ের পরিমাণ (%)")
    max_uses = models.PositiveIntegerField(default=100, help_text="সর্বোচ্চ ব্যবহার সংখ্যা")
    used_count = models.PositiveIntegerField(default=0)
    valid_until = models.DateTimeField(null=True, blank=True, help_text="মেয়াদ শেষ হওয়ার তারিখ")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant", "code"],
                name="unique_coupon_code_per_tenant",
            )
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] Coupon: {self.code} ({self.discount_percent}%)"


class ChatbotProfile(TenantAwareModel):
    """Tenant-isolated AI Chatbot Knowledge Base profile for each coaching center."""

    is_active = models.BooleanField(default=True)
    established_info = models.TextField(
        blank=True,
        default="",
        help_text="কোচিং কত বছর ধরে চলছে / অভিজ্ঞতা",
    )
    teaching_style = models.TextField(
        blank=True,
        default="",
        help_text="ক্লাস পদ্ধতি, লাইভ/রেকর্ডেড, এক্সাম ও ডাউট সলভিং",
    )
    courses_and_fees = models.TextField(
        blank=True,
        default="",
        help_text="কোর্স ও ভর্তি ফি সংক্রান্ত বিস্তারিত",
    )
    results_and_reviews = models.TextField(
        blank=True,
        default="",
        help_text="সাফল্যের হার ও শিক্ষার্থীদের অর্জন",
    )
    support_phone = models.CharField(
        max_length=40,
        blank=True,
        default="",
        help_text="সাপোর্ট ফোন / WhatsApp নম্বর",
    )
    office_address = models.TextField(
        blank=True,
        default="",
        help_text="অফিস বা ক্যাম্পাসের ঠিকানা",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["tenant"],
                name="unique_chatbot_profile_per_tenant",
            )
        ]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        from django.core.cache import cache

        cache.delete(f"chatbot_kb_tenant_{self.tenant_id}")

    def __str__(self):
        return f"[{self.tenant.slug}] ChatbotProfile"


class ChatbotFAQ(TenantAwareModel):
    """Custom Question & Answer knowledge base entries scoped strictly to a coaching center."""

    question = models.CharField(max_length=500)
    answer = models.TextField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        from django.core.cache import cache

        cache.delete(f"chatbot_kb_tenant_{self.tenant_id}")

    def delete(self, *args, **kwargs):
        tid = self.tenant_id
        super().delete(*args, **kwargs)
        from django.core.cache import cache

        cache.delete(f"chatbot_kb_tenant_{tid}")

    def __str__(self):
        return f"[{self.tenant.slug}] FAQ: {self.question[:50]}"


class ChatbotLead(TenantAwareModel):
    """Leads captured by the chatbot when a student asks an unanswered question."""

    student_name = models.CharField(max_length=150, blank=True, default="")
    student_phone = models.CharField(max_length=40)
    unanswered_question = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"[{self.tenant.slug}] Lead: {self.student_phone}"


# Aliases for multi-tenant exam & question models
TenantExam = Exam
TenantMCQ = ExamQuestion


class MCQCategory(models.Model):
    """Global competitive & academic exam categories across Bangladesh."""

    name = models.CharField(max_length=150, unique=True)
    slug = models.SlugField(max_length=160, unique=True)
    description = models.TextField(blank=True, default="")
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=1)

    class Meta:
        ordering = ["order", "name"]
        verbose_name = "Master MCQ Category"
        verbose_name_plural = "Master MCQ Categories"

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        from django.core.cache import cache

        cache.delete("master_mcq_categories_summary")

    def __str__(self):
        return self.name


class MasterMCQ(models.Model):
    """Global Centralized Master Question Bank managed by Super Admin."""

    class Difficulty(models.TextChoices):
        EASY = "Easy", "Easy"
        MEDIUM = "Medium", "Medium"
        HARD = "Hard", "Hard"

    class CorrectOption(models.TextChoices):
        A = "A", "A"
        B = "B", "B"
        C = "C", "C"
        D = "D", "D"

    category = models.ForeignKey(
        MCQCategory, on_delete=models.CASCADE, related_name="master_mcqs"
    )
    subject = models.CharField(max_length=120, db_index=True)
    topic = models.CharField(max_length=160, blank=True, default="", db_index=True)
    question_text = models.TextField()
    option_a = models.CharField(max_length=500)
    option_b = models.CharField(max_length=500)
    option_c = models.CharField(max_length=500)
    option_d = models.CharField(max_length=500)
    correct_option = models.CharField(
        max_length=2, choices=CorrectOption.choices, default=CorrectOption.A
    )
    explanation = models.TextField(blank=True, default="")
    difficulty = models.CharField(
        max_length=16,
        choices=Difficulty.choices,
        default=Difficulty.MEDIUM,
        db_index=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        indexes = [
            models.Index(fields=["category", "subject", "difficulty"]),
            models.Index(fields=["subject", "difficulty"]),
        ]

    @staticmethod
    def bump_cache_version():
        from django.core.cache import cache

        try:
            cache.incr("master_mcq_bank_version")
        except Exception:
            cache.set("master_mcq_bank_version", int(cache.get("master_mcq_bank_version", 1)) + 1, 86400)
        cache.delete("master_mcq_categories_summary")

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        self.bump_cache_version()

    def delete(self, *args, **kwargs):
        super().delete(*args, **kwargs)
        self.bump_cache_version()

    def __str__(self):
        return f"[{self.category.name} | {self.subject}] {self.question_text[:45]}"
