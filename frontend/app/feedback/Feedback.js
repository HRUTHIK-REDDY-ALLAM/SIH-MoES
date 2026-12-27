"use client";

import { useState } from "react";
import { Band, Choice, Heading, PageTitle, Sent, Waiting } from "@/app/components/Basics";
import { Icon } from "@/app/components/Icons";
import { post, useData } from "@/app/lib/data";
import { useSite } from "@/app/lib/site";

const REPO = "https://github.com/HRUTHIK-REDDY-ALLAM/SIH-MoES";

function Form() {
  const { chosen } = useSite();
  const [topic, setTopic] = useState("forecast");
  const [rating, setRating] = useState(null);
  const [text, setText] = useState("");
  const [state, setState] = useState("");
  const send = async (e) => {
    e.preventDefault();
    if (!rating && !text.trim()) {
      setState("Give a rating or write a few words first.");
      return;
    }
    setState("sending");
    try {
      await post("/api/feedback", { topic, rating, text, page: "/feedback/", lang: chosen });
      setState("done");
    } catch (x) {
      setState(x.status === 429 ? "You have sent several messages. Please try again in an hour." : "The message could not be sent. Check your connection and try again.");
    }
  };
  if (state === "done")
    return (
      <Sent className="notice">
        <strong>Thank you.</strong> Your feedback was saved.
      </Sent>
    );
  return (
    <form className="stack" onSubmit={send} onChange={() => setState("")}>
      <fieldset className="field">
        <legend>What is it about?</legend>
        <Choice label="What is it about?" value={topic} onChange={setTopic} options={[["forecast", "Forecast"], ["advice", "Crop advice"], ["website", "Website"], ["other", "Something else"]]} />
      </fieldset>
      <fieldset className="field">
        <legend>How useful was it?</legend>
        <Choice label="How useful was it?" value={rating} onChange={(v) => {
            setRating(v);
            setState("");
          }} options={[[1, "1", "not at all"], [2, "2"], [3, "3"], [4, "4"], [5, "5", "very"]]} />
      </fieldset>
      <label className="field" style={{ display: "block" }}>
        <span className="label">Your words</span>
        <textarea value={text} maxLength={2000} onChange={(e) => setText(e.target.value)} />
      </label>
      <p className="small soft">Please do not write your name or phone number. We cannot answer from here.</p>
      {state && state !== "sending" && (
        <p className="error" role="alert">
          {state}
        </p>
      )}
      <button type="submit" className="button solid" disabled={state === "sending"}>
        Send feedback
      </button>
    </form>
  );
}

export default function Feedback() {
  const server = useData("/api/config");
  const contact = server.data?.contact;
  return (
    <>
      <PageTitle title="Feedback and contact" text="Was a forecast wrong in your village? Is a text unclear? Tell us." />
      <Band>
        <div className="grid two">
          <div>
            <Heading icon="chat" title="Feedback" />
            {server.data ? <Form /> : server.error ? <p className="notice">This copy of the website cannot receive feedback. Please use GitHub.</p> : <Waiting />}
          </div>
          <div id="contact">
            <Heading icon="people" title="Contact" />
            <div className="stack">
              <p>
                <strong>Team Utkarsh</strong>
                <br />
                Winners of Smart India Hackathon 2025
              </p>
              {contact && (
                <p>
                  <a href={contact.includes("@") ? `mailto:${contact.replace(/^mailto:/, "")}` : contact}>{contact.replace(/^mailto:/, "")}</a>
                </p>
              )}
              <a className="button" href={`${REPO}/issues`} target="_blank" rel="noreferrer">
                <Icon name="file" /> Report a problem on GitHub
              </a>
            </div>
          </div>
        </div>
      </Band>
    </>
  );
}
