import Testing
@testable import FreefallApp
@testable import FreefallCore

@MainActor
struct ExternalBrainDisclosureTests {
    @Test func aTunnelDoesNotClaimThatDataStaysOnThisMac() {
        let state = onboardingState()
        state.provider = "Demo"
        state.autoStartBrain = false
        state.brainURL = "ws://127.0.0.1:18765/v1/session"
        state.brainReportsVoiceLocal = true  // local to the laptop, not this Mac
        #expect(!state.voiceStaysLocal)
        #expect(state.shownRecipients.contains { $0.contains("external brain") && $0.contains("18765") })
        #expect(!state.disclosureText.contains("on this Mac only"))
        #expect(!state.disclosureText.contains("stay on this Mac"))
        #expect(state.disclosureText.contains("another computer"))
        #expect(state.disclosureText.contains("retain"))
    }

    @Test func changingTheExternalEndpointRequiresConsentAgain() {
        let state = onboardingState()
        state.provider = "Demo"
        state.autoStartBrain = false
        state.brainURL = "ws://127.0.0.1:18765/v1/session"
        state.consent.accept(state.shownRecipients)
        #expect(state.disclosureAccepted)
        state.brainURL = "ws://127.0.0.1:18766/v1/session"
        #expect(!state.disclosureAccepted)
    }

    @Test func externalBrainAddressesNeverShowCredentialsOrQueryValues() {
        let state = onboardingState()
        state.provider = "Demo"
        state.autoStartBrain = false
        state.brainURL = "wss://user:test-password@laptop.example:9876/v1/session?token=test-secret"
        #expect(state.shownRecipients.contains { $0.contains("laptop.example:9876") })
        #expect(!state.disclosureText.contains("test-password"))
        #expect(!state.disclosureText.contains("test-secret"))
    }
}
