.class public final Lcom/apkde/trainer/TrainerItems;
.super Ljava/lang/Object;
.source "TrainerItems.java"

# EXTENSION POINT. The menu is blank on purpose.
# register() runs once when the panel is built: p0 = Context (the Activity), p1 = the panel (vertical LinearLayout).
# Add your items here: create a View, then  invoke-virtual {p1, <view>}, Landroid/view/ViewGroup;->addView(Landroid/view/View;)V

.method public static register(Landroid/content/Context;Landroid/widget/LinearLayout;)V
    .locals 0

    return-void
.end method
