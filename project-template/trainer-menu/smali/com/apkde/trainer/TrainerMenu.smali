.class public final Lcom/apkde/trainer/TrainerMenu;
.super Ljava/lang/Object;
.source "TrainerMenu.java"

# Blank trainer menu: one floating "MENU" button + an EMPTY panel. No game logic.
# Add menu items in TrainerItems.register(). Install steps: ../../../../README-TH.md

.field private static panel:Landroid/widget/LinearLayout;


# Call from an Activity (onResume). Safe to call many times: the button is added only once.
.method public static attach(Landroid/app/Activity;)V
    .locals 8

    if-eqz p0, :cond_end

    :try_start_0
    invoke-virtual {p0}, Landroid/app/Activity;->getWindow()Landroid/view/Window;

    move-result-object v0

    invoke-virtual {v0}, Landroid/view/Window;->getDecorView()Landroid/view/View;

    move-result-object v0

    check-cast v0, Landroid/view/ViewGroup;

    const-string v1, "apkde_trainer_button"

    invoke-virtual {v0, v1}, Landroid/view/View;->findViewWithTag(Ljava/lang/Object;)Landroid/view/View;

    move-result-object v2

    if-nez v2, :cond_end

    # ---- panel (hidden until MENU is tapped) ----
    new-instance v3, Landroid/widget/LinearLayout;

    invoke-direct {v3, p0}, Landroid/widget/LinearLayout;-><init>(Landroid/content/Context;)V

    const/4 v4, 0x1

    invoke-virtual {v3, v4}, Landroid/widget/LinearLayout;->setOrientation(I)V

    const v4, -0x4d000000

    invoke-virtual {v3, v4}, Landroid/view/View;->setBackgroundColor(I)V

    const/16 v4, 0x18

    invoke-virtual {v3, v4, v4, v4, v4}, Landroid/view/View;->setPadding(IIII)V

    const/16 v4, 0x8

    invoke-virtual {v3, v4}, Landroid/view/View;->setVisibility(I)V

    new-instance v5, Landroid/widget/TextView;

    invoke-direct {v5, p0}, Landroid/widget/TextView;-><init>(Landroid/content/Context;)V

    const-string v6, "Trainer Menu"

    invoke-virtual {v5, v6}, Landroid/widget/TextView;->setText(Ljava/lang/CharSequence;)V

    const/4 v6, -0x1

    invoke-virtual {v5, v6}, Landroid/widget/TextView;->setTextColor(I)V

    invoke-virtual {v3, v5}, Landroid/view/ViewGroup;->addView(Landroid/view/View;)V

    invoke-static {p0, v3}, Lcom/apkde/trainer/TrainerItems;->register(Landroid/content/Context;Landroid/widget/LinearLayout;)V

    new-instance v5, Landroid/widget/FrameLayout$LayoutParams;

    const/4 v6, -0x2

    invoke-direct {v5, v6, v6}, Landroid/widget/FrameLayout$LayoutParams;-><init>(II)V

    const/16 v6, 0x33

    iput v6, v5, Landroid/widget/FrameLayout$LayoutParams;->gravity:I

    const/16 v6, 0x10

    const/16 v7, 0xdc

    const/4 v4, 0x0

    invoke-virtual {v5, v6, v7, v4, v4}, Landroid/view/ViewGroup$MarginLayoutParams;->setMargins(IIII)V

    invoke-virtual {v0, v3, v5}, Landroid/view/ViewGroup;->addView(Landroid/view/View;Landroid/view/ViewGroup$LayoutParams;)V

    sput-object v3, Lcom/apkde/trainer/TrainerMenu;->panel:Landroid/widget/LinearLayout;

    # ---- floating MENU button (carries the tag used above to avoid adding twice) ----
    new-instance v3, Landroid/widget/Button;

    invoke-direct {v3, p0}, Landroid/widget/Button;-><init>(Landroid/content/Context;)V

    const-string v4, "MENU"

    invoke-virtual {v3, v4}, Landroid/widget/TextView;->setText(Ljava/lang/CharSequence;)V

    invoke-virtual {v3, v1}, Landroid/view/View;->setTag(Ljava/lang/Object;)V

    new-instance v4, Lcom/apkde/trainer/TrainerMenu$Toggle;

    invoke-direct {v4}, Lcom/apkde/trainer/TrainerMenu$Toggle;-><init>()V

    invoke-virtual {v3, v4}, Landroid/view/View;->setOnClickListener(Landroid/view/View$OnClickListener;)V

    new-instance v5, Landroid/widget/FrameLayout$LayoutParams;

    const/4 v6, -0x2

    invoke-direct {v5, v6, v6}, Landroid/widget/FrameLayout$LayoutParams;-><init>(II)V

    const/16 v6, 0x33

    iput v6, v5, Landroid/widget/FrameLayout$LayoutParams;->gravity:I

    const/16 v6, 0x10

    const/16 v7, 0x78

    const/4 v4, 0x0

    invoke-virtual {v5, v6, v7, v4, v4}, Landroid/view/ViewGroup$MarginLayoutParams;->setMargins(IIII)V

    invoke-virtual {v0, v3, v5}, Landroid/view/ViewGroup;->addView(Landroid/view/View;Landroid/view/ViewGroup$LayoutParams;)V

    :cond_end
    :try_end_0
    .catch Ljava/lang/Throwable; {:try_start_0 .. :try_end_0} :catch_0

    return-void

    :catch_0
    move-exception v0

    return-void
.end method


# Show / hide the panel (called by the MENU button).
.method public static toggle()V
    .locals 2

    sget-object v0, Lcom/apkde/trainer/TrainerMenu;->panel:Landroid/widget/LinearLayout;

    if-eqz v0, :cond_end

    invoke-virtual {v0}, Landroid/view/View;->getVisibility()I

    move-result v1

    if-nez v1, :cond_show

    const/16 v1, 0x8

    goto :cond_set

    :cond_show
    const/4 v1, 0x0

    :cond_set
    invoke-virtual {v0, v1}, Landroid/view/View;->setVisibility(I)V

    :cond_end
    return-void
.end method
