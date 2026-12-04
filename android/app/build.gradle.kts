plugins { id("com.android.application"); id("org.jetbrains.kotlin.android"); id("org.jetbrains.kotlin.plugin.compose") }
android {
 namespace = "dev.dashboard"
 compileSdk = 35
 buildToolsVersion = "35.0.0"
 defaultConfig { applicationId = "dev.dashboard"; minSdk = 26; targetSdk = 35; versionCode = 1; versionName = "0.1" }
 compileOptions { sourceCompatibility = JavaVersion.VERSION_17; targetCompatibility = JavaVersion.VERSION_17 }
 kotlinOptions { jvmTarget = "17" }
 buildFeatures { compose = true }
}
dependencies {
 testImplementation("junit:junit:4.13.2")
 testImplementation("org.json:json:20240303")
 implementation("androidx.compose.ui:ui-tooling-preview")
 debugImplementation("androidx.compose.ui:ui-tooling")
 implementation("io.coil-kt:coil-compose:2.7.0")
 implementation("androidx.media3:media3-exoplayer:1.6.1")
 implementation("androidx.media3:media3-exoplayer-hls:1.6.1")
 implementation("androidx.media3:media3-exoplayer-rtsp:1.6.1")
 implementation("androidx.media3:media3-ui-compose:1.6.1")
 implementation(platform("androidx.compose:compose-bom:2024.12.01"))
 implementation("androidx.lifecycle:lifecycle-runtime-compose:2.8.7")
 implementation("androidx.savedstate:savedstate-ktx:1.2.1")
 implementation("androidx.activity:activity-compose:1.9.3")
 implementation("androidx.compose.foundation:foundation")
 implementation("androidx.tv:tv-material:1.0.0")
 implementation("com.squareup.okhttp3:okhttp:4.12.0")
}
