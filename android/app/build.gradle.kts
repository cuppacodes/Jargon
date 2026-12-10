plugins { id("com.android.application") }

android {
    namespace = "app.jargon"
    compileSdk = 36
    defaultConfig {
        applicationId = "app.jargon"
        minSdk = 26
        targetSdk = 36
        versionCode = 1
        versionName = "0.1"
        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"
        ndk { abiFilters += listOf("arm64-v8a", "armeabi-v7a") }
    }
    buildTypes {
        release { signingConfig = signingConfigs.getByName("debug") } // no store release yet
    }
    androidResources { noCompress += "onnx" } // loads faster
    packaging { jniLibs { useLegacyPackaging = true } } // smaller download
}

dependencies {
    implementation(files("libs/sherpa-onnx.aar"))
    testImplementation("junit:junit:4.13.2")
    androidTestImplementation("androidx.test:runner:1.7.0")
    androidTestImplementation("androidx.test.ext:junit:1.3.0")
}
