\version "2.24.3"

#(define title      "Accompaniments")
#(define title-font "")
#(define source     "")
#(define total-page 5)

\include "../template/base.ly"

melody = { 
  | g'2 e'2 | g'4 g'4 e'2 | g'4 g'4 e'4 a'4 | g'4 g'4 e'2 | f'2 d'2 | f'4 f'4 d'2 | g'4 f'4 e'4 d'4 | e'4 c'4 c'2 | \break 
}

% --- 1. SUSTAINED BLOCK ---
sustainedBlock = { 
  \mark \markup { \bold "Sustained Block" }
  \repeat unfold 4 { <c e g>1 | } 
  \repeat unfold 4 { <d g b>1 | } 
}

sustainedBlockWithRhythmicAcceleration = { 
  \mark \markup { \bold "Sustained Block (Rhythmic Acceleration)" }
  \repeat unfold 3 { <c e g>1 | } 
  <c e g>2 <g b d'>2 | % Measure 4: Turnaround speeds up to half notes
  \repeat unfold 3 { <d g b>1 | } 
  <g, d g>2 <c e g>2 | % Measure 8: V-I cadence resolves the phrase
}

sustainedBlockWithWalkUp = { 
  \mark \markup { \bold "Sustained Block (IV-V-I Walk-Up)" }
  \repeat unfold 4 { <c e g>1 | } 
  \repeat unfold 2 { <d g b>1 | } 
  <c f a>2 <d g b>2 | % Measure 7: Steps up through F Major to G Major
  <c e g>1 | % Measure 8: Resolves home to C Major
}

% --- 2. BROKEN TRIAD ---
brokenTriad = { 
  \mark \markup { \bold "Broken Triad" }
  \repeat unfold 4 { c4 e4 g4 e4 | } 
  \repeat unfold 4 { d4 g4 b4 g4 | } 
}

brokenTriadWithAuthenticCadence = { 
  \mark \markup { \bold "Broken Triad (Authentic Cadence)" }
  \repeat unfold 4 { c4 e4 g4 e4 | } 
  \repeat unfold 3 { d4 g4 b4 g4 | } 
  c4 e4 g2 | % Measure 8: Abandons the 4th beat to rest on a solid C Major root
}

% --- 3. ALBERTI BASS ---
albertiBass = { 
  \mark \markup { \bold "Alberti Bass" }
  \repeat unfold 4 { c8 g8 e8 g8 c8 g8 e8 g8 | } 
  \repeat unfold 4 { d8 b8 g8 b8 d8 b8 g8 b8 | } 
}

albertiBassWithBrakePedal = { 
  \mark \markup { \bold "Alberti Bass (Brake Pedal)" }
  \repeat unfold 4 { c8 g8 e8 g8 c8 g8 e8 g8 | } 
  \repeat unfold 3 { d8 b8 g8 b8 d8 b8 g8 b8 | } 
  <c, c e g>1 | % Measure 8: Hard stop on a wide block chord
}

albertiBassWithAuthenticCadence = { 
  \mark \markup { \bold "Alberti Bass (V-I Cadence)" }
  \repeat unfold 4 { c8 g8 e8 g8 c8 g8 e8 g8 | } 
  \repeat unfold 3 { d8 b8 g8 b8 d8 b8 g8 b8 | } 
  c8 g8 e8 g8 c2 | % Measure 8: Half measure of engine, half measure of resolution
}

% --- 4. BOOM-CHUCK ---
boomChuck = { 
  \mark \markup { \bold "Boom-Chuck" }
  \repeat unfold 4 { c4 <e g>4 g,4 <e g>4 | } 
  \repeat unfold 4 { d4 <g b>4 g,4 <g b>4 | } 
}

boomChuckWithWalkUp = { 
  \mark \markup { \bold "Boom-Chuck (Walk-Up Ending)" }
  \repeat unfold 4 { c4 <e g>4 g,4 <e g>4 | } 
  \repeat unfold 2 { d4 <g b>4 g,4 <g b>4 | } 
  f,4 <a c'>4 g,4 <g b>4 | % Measure 7: F Major (IV) to G Major (V)
  c4 <e g>4 c2 | % Measure 8: Resolves to C
}

% --- 5. POP BALLAD ARPEGGIO ---
popArpeggio = { 
  \mark \markup { \bold "Pop Ballad Arpeggio" }
  \repeat unfold 4 { c8 g8 c'8 e'8 g'8 e'8 c'8 g8 | } 
  \repeat unfold 4 { g,8 d8 g8 b8 d'8 b8 g8 d8 | } 
}

popArpeggioWithBrakePedal = { 
  \mark \markup { \bold "Pop Ballad Arpeggio (Brake Pedal)" }
  \repeat unfold 4 { c8 g8 c'8 e'8 g'8 e'8 c'8 g8 | } 
  \repeat unfold 3 { g,8 d8 g8 b8 d'8 b8 g8 d8 | } 
  <c, c g c'>1 | % Measure 8: Engine abruptly stops on a wide, cinematic C chord
}

% --- 6. SYNCOPATED PUSH ---
syncopatedPush = { 
  \mark \markup { \bold "Syncopated Push" }
  \repeat unfold 4 { <c e g>4 r8 <c e g>8 ~ <c e g>2 | } 
  \repeat unfold 4 { <d g b>4 r8 <d g b>8 ~ <d g b>2 | } 
}

syncopatedPushWithRhythmicAcceleration = { 
  \mark \markup { \bold "Syncopated Push (Rhythmic Acceleration)" }
  \repeat unfold 3 { <c e g>4 r8 <c e g>8 ~ <c e g>2 | } 
  <c e g>4 <c e g>4 <d g b>4 <d g b>4 | % Measure 4: Abandons syncopation for driving quarter notes
  \repeat unfold 3 { <d g b>4 r8 <d g b>8 ~ <d g b>2 | } 
  <g, d g>4 <g, d g>4 <c e g>2 | % Measure 8: Quarter-note tension resolving to half-note C
}

% --- 7. DRIVING OCTAVES ---
drivingOctaves = { 
  \mark \markup { \bold "Driving Octaves" }
  \repeat unfold 4 { <c, c>8 <c, c>8 <c, c>8 <c, c>8 <c, c>8 <c, c>8 <c, c>8 <c, c>8 | } 
  \repeat unfold 4 { <g,, g,>8 <g,, g,>8 <g,, g,>8 <g,, g,>8 <g,, g,>8 <g,, g,>8 <g,, g,>8 <g,, g,>8 | } 
}

drivingOctavesWithBrakePedal = { 
  \mark \markup { \bold "Driving Octaves (Brake Pedal)" }
  \repeat unfold 4 { <c, c>8 <c, c>8 <c, c>8 <c, c>8 <c, c>8 <c, c>8 <c, c>8 <c, c>8 | } 
  \repeat unfold 3 { <g,, g,>8 <g,, g,>8 <g,, g,>8 <g,, g,>8 <g,, g,>8 <g,, g,>8 <g,, g,>8 <g,, g,>8 | } 
  <c,, c, c>1 | % Measure 8: Classic rock ending, single power chord strike
}

% --- 8. ALTERNATING BASS ---
alternatingBass = { 
  \mark \markup { \bold "Alternating Bass" }
  \repeat unfold 4 { c2 g,2 | } 
  \repeat unfold 4 { g,2 d2 | } 
}

% --- 9. 4/4 STRIDE PULSE ---
fourFourPulse = { 
  \mark \markup { \bold "4/4 Stride Pulse" }
  \repeat unfold 4 { c4 <e g>4 <e g>4 <e g>4 | } 
  \repeat unfold 4 { g,4 <d g b>4 <d g b>4 <d g b>4 | } 
}

fourFourPulseWithBrakePedal = { 
  \mark \markup { \bold "4/4 Stride Pulse (Brake Pedal)" }
  \repeat unfold 4 { c4 <e g>4 <e g>4 <e g>4 | } 
  \repeat unfold 3 { g,4 <d g b>4 <d g b>4 <d g b>4 | } 
  <c e g>1 | % Measure 8: Ceases the bouncing rhythm for a clean resolution
}

\score {
  \new PianoStaff <<
    \chords {
    }
    \new Staff {
      \tempo 4 = 96
      \clef treble
      \key c \major
      \time 4/4
      
      \repeat unfold 19 { \melody }
    }
    \new Staff {
      \clef bass
      \key c \major
      \time 4/4
      
      \sustainedBlock
      \sustainedBlockWithRhythmicAcceleration
      \sustainedBlockWithWalkUp
      \brokenTriad
      \brokenTriadWithAuthenticCadence
      \albertiBass
      \albertiBassWithBrakePedal
      \albertiBassWithAuthenticCadence
      \boomChuck
      \boomChuckWithWalkUp
      \popArpeggio
      \popArpeggioWithBrakePedal
      \syncopatedPush
      \syncopatedPushWithRhythmicAcceleration
      \drivingOctaves
      \drivingOctavesWithBrakePedal
      \alternatingBass
      \fourFourPulse
      \fourFourPulseWithBrakePedal
    }
  >>
  \layout {
    \context {
      \Score
      \override RehearsalMark.padding = #2
      \override RehearsalMark.font-size = #0
    }
  }
  \midi {}
}
