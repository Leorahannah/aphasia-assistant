// Calibration content. Each option is tagged with style traits so the backend
// can summarise how the person tends to write.
// Traits: casual, long, emoji, excited, slang (1 = yes, 0 = no)

const t = (casual, long, emoji, excited, slang) => ({ casual, long, emoji, excited, slang });

export const PHRASING = [
  {
    situation: "A friend invites you to dinner on Friday. You can go.",
    options: [
      { text: "Sounds great, count me in.", traits: t(1, 0, 0, 0, 0) },
      { text: "omg yesss can't wait!! 😊", traits: t(1, 0, 1, 1, 1) },
      { text: "Thank you for inviting me, I'd be happy to join you on Friday.", traits: t(0, 1, 0, 0, 0) },
      { text: "Yes! I'd love to 🙂", traits: t(1, 0, 1, 1, 0) },
    ],
  },
  {
    situation: "You're running about 10 minutes late to meet someone.",
    options: [
      { text: "running late sorry!! 10 min", traits: t(1, 0, 0, 1, 1) },
      { text: "I'm so sorry, I'm running about ten minutes behind. I'll be there soon.", traits: t(0, 1, 0, 0, 0) },
      { text: "10 min late 😅", traits: t(1, 0, 1, 0, 1) },
      { text: "Running 10 minutes late, sorry!", traits: t(1, 0, 0, 0, 0) },
    ],
  },
  {
    situation: "Someone asks how you're feeling after being sick.",
    options: [
      { text: "Much better, thanks for asking.", traits: t(1, 0, 0, 0, 0) },
      { text: "better now, still kinda tired tho", traits: t(1, 0, 0, 0, 1) },
      { text: "I'm feeling a lot better today, thank you. Still a little tired, but getting there.", traits: t(0, 1, 0, 0, 0) },
      { text: "so much better!! 💪", traits: t(1, 0, 1, 1, 1) },
    ],
  },
  {
    situation: "Your sister sent you a birthday gift.",
    options: [
      { text: "I LOVE it!! thank youuu ❤️", traits: t(1, 0, 1, 1, 1) },
      { text: "Thank you so much, that was really thoughtful of you.", traits: t(0, 1, 0, 0, 0) },
      { text: "Thanks! Love it.", traits: t(1, 0, 0, 0, 0) },
      { text: "ahh thank u, love it 🥰", traits: t(1, 0, 1, 1, 1) },
    ],
  },
  {
    situation: "You can't make it to plans tonight.",
    options: [
      { text: "Can't make it tonight, sorry. Rain check?", traits: t(1, 0, 0, 0, 0) },
      { text: "ugh can't tonight 😩 next time!!", traits: t(1, 0, 1, 1, 1) },
      { text: "I'm really sorry, but I won't be able to make it tonight. Can we reschedule?", traits: t(0, 1, 0, 0, 0) },
      { text: "cant tonight sorry", traits: t(1, 0, 0, 0, 1) },
    ],
  },
  {
    situation: "You want someone at home to pick up milk.",
    options: [
      { text: "can u grab milk on the way home?", traits: t(1, 0, 0, 0, 1) },
      { text: "Could you please pick up some milk on your way home? Thank you!", traits: t(0, 1, 0, 0, 0) },
      { text: "Milk please! 🥛", traits: t(1, 0, 1, 1, 0) },
      { text: "Can you get milk?", traits: t(1, 0, 0, 0, 0) },
    ],
  },
  {
    situation: "A friend tells you they got a new job.",
    options: [
      { text: "Congratulations! That's wonderful news, you really deserve it.", traits: t(0, 1, 0, 1, 0) },
      { text: "WHAT omg congrats!!! 🎉🎉", traits: t(1, 0, 1, 1, 1) },
      { text: "Congrats, that's awesome!", traits: t(1, 0, 0, 1, 0) },
      { text: "congrats 👏", traits: t(1, 0, 1, 0, 1) },
    ],
  },
  {
    situation: "Saying goodnight to a family member.",
    options: [
      { text: "Goodnight, love you.", traits: t(1, 0, 0, 0, 0) },
      { text: "night!! love u 💕", traits: t(1, 0, 1, 1, 1) },
      { text: "Goodnight! Sleep well, talk to you tomorrow.", traits: t(0, 1, 0, 0, 0) },
      { text: "gn ❤️", traits: t(1, 0, 1, 0, 1) },
    ],
  },
];

export const SCENARIOS = [
  "You're making a plan with your mom to go to the park, but you can only go in the afternoon because you're busy right now. How would you text her?",
  "A friend asks how your doctor's appointment went. It went fine, but you're really tired.",
  "A coworker asks if you want to grab coffee tomorrow morning. You'd like to.",
];
