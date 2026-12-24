import pathlib

pathlib.Path("app/src/main/java/com/prizm/studio").mkdir(parents=True, exist_ok=True)
pathlib.Path("app/src/main/res/drawable").mkdir(parents=True, exist_ok=True)

pathlib.Path("settings.gradle").write_text('''pluginManagement {
    repositories {
        google()
        mavenCentral()
        gradlePluginPortal()
    }
}
dependencyResolutionManagement {
    repositoriesMode.set(RepositoriesMode.FAIL_ON_PROJECT_REPOS)
    repositories {
        google()
        mavenCentral()
    }
}
rootProject.name = "PRIZM STUDIO"
include(":app")
''')

pathlib.Path("build.gradle").write_text('''plugins {
    id("com.android.application") version "8.2.2" apply false
    id("org.jetbrains.kotlin.android") version "1.9.22" apply false
}
''')

pathlib.Path("gradle.properties").write_text("org.gradle.jvmargs=-Xmx3072m\nandroid.useAndroidX=true\n")

pathlib.Path("app/build.gradle").write_text('''plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
}
android {
    namespace = "com.prizm.studio"
    compileSdk = 34
    defaultConfig {
        applicationId = "com.prizm.studio"
        minSdk = 26
        targetSdk = 34
        versionCode = 1
        versionName = "1.0"
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }
    kotlinOptions { jvmTarget = "17" }
}
dependencies {
    implementation("androidx.core:core-ktx:1.12.0")
    implementation("androidx.appcompat:appcompat:1.6.1")
    implementation("com.google.android.material:material:1.11.0")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-android:1.7.3")
}
''')

manifest = '''<?xml version="1.0" encoding="utf-8"?>
<manifest xmlns:android="http://android.com">
    <uses-permission android:name="android.permission.POST_NOTIFICATIONS"/>
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE"/>
    <uses-permission android:name="android.permission.FOREGROUND_SERVICE_DATA_SYNC"/>
    <uses-permission android:name="android.permission.WAKE_LOCK"/>
    <uses-permission android:name="android.permission.READ_MEDIA_VIDEO"/>
    <uses-permission android:name="android.permission.READ_EXTERNAL_STORAGE" android:maxSdkVersion="32"/>
    <uses-permission android:name="android.permission.WRITE_EXTERNAL_STORAGE" android:maxSdkVersion="29"/>
    <application android:allowBackup="true" android:icon="@drawable/prizm_logo" android:roundIcon="@drawable/prizm_logo" android:label="PRIZM STUDIO" android:supportsRtl="true" android:theme="@style/Theme.MaterialComponents.DayNight.NoActionBar">
        <activity android:name=".MainActivity" android:exported="true" android:screenOrientation="portrait">
            <intent-filter>
                <action android:name="android.intent.action.MAIN"/>
                <category android:name="android.intent.category.LAUNCHER"/>
            </intent-filter>
        </activity>
        <service android:name=".VideoProcessService" android:enabled="true" android:exported="false" android:foregroundServiceType="dataSync"/>
    </application>
</manifest>'''
pathlib.Path("app/src/main/AndroidManifest.xml").write_text(manifest.replace("http://android.com", "http://android.com"))
